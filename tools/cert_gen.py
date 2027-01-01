# -*- coding: utf-8 -*-
"""
cert_gen.py —— 证照模板改字引擎（配置驱动版，2024-11 定稿）

设计要点
  1. 一份 JSON 描述「模板 + 字段坐标 + 新内容」，换证书只改配置，不动代码
  2. 字号按「二值墨迹高度」二分校准，和原文字逐像素等高
  3. 小字/证号/日期用「字距求解」精确补齐原墨迹宽度，不做整行横向拉伸
  4. 擦除后回填纸纹 + 清暗点 + 中值滤波，无残留噪点
  5. 条码/二维码按原尺寸整数倍重绘，并做对比度增强

用法
  python tools/cert_gen.py --config cert/42500948.json
  python tools/cert_gen.py --config cert/42500948.json --out custom.jpg --probe
"""
import argparse
import json
import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = {
    "songti": r"C:\Windows\Fonts\simsun.ttc",
    "songti_bold": r"C:\Windows\Fonts\simsunb.ttc",
    "heiti": r"C:\Windows\Fonts\simhei.ttf",
    "times": r"C:\Windows\Fonts\times.ttf",
    "arial": r"C:\Windows\Fonts\arial.ttf",
}


# ---------------- 基础像素工具 ----------------
def ink_mask(arr, thr=150):
    R = arr[..., 0].astype(np.int16)
    G = arr[..., 1].astype(np.int16)
    B = arr[..., 2].astype(np.int16)
    mx = np.maximum(np.maximum(R, G), B)
    return (mx < thr) & ~((B - R > 55) & (B > 90))


def ink_box(arr, region, thr=150):
    x1, y1, x2, y2 = region
    m = ink_mask(arr[y1:y2, x1:x2], thr)
    if not m.any():
        return None
    ys, xs = np.where(m)
    return (x1 + int(xs.min()), y1 + int(ys.min()), x1 + int(xs.max()) + 1, y1 + int(ys.max()) + 1)


def ink_color(arr, box):
    x1, y1, x2, y2 = box
    sub = arr[y1:y2, x1:x2]
    m = ink_mask(sub)
    sel = sub.reshape(-1, 3)[m.reshape(-1)]
    if len(sel) == 0:
        return (24, 24, 24)
    lum = sel.astype(np.float32) @ np.array([.299, .587, .114], np.float32)
    sel = sel[lum <= np.percentile(lum, 40)]
    return tuple(int(v) for v in np.median(sel, axis=0))


def _clean_row(arr, y, x1, x2, step, row_thr=222.0):
    H = arr.shape[0]
    yy = y + step * 2
    for _ in range(50):
        if not (0 <= yy < H):
            return None
        row = arr[yy, x1:x2]
        if len(row) and (row.min(1) > row_thr).mean() > 0.985:
            return np.median(row, axis=0)
        yy += step
    return None


def clean_box(img, box, pad=3, feather=2, kill_dark=0, row_thr=222.0):
    """纸张底擦除：上下干净行中位色做垂直渐变 + 纸纹噪点 + 羽化 + 可选清暗点"""
    arr = np.array(img).astype(np.float32)
    H, W = arr.shape[:2]
    x1, y1, x2, y2 = box
    x1, y1 = max(0, x1 - pad), max(0, y1 - pad)
    x2, y2 = min(W, x2 + pad), min(H, y2 + pad)

    top = _clean_row(arr, y1, x1, x2, -1, row_thr)
    bot = _clean_row(arr, y2, x1, x2, +1, row_thr)
    if top is None and bot is None:
        paper = arr[arr.min(2) > 235]
        base = np.median(paper, axis=0) if len(paper) else np.array([252., 252., 252.])
        top = bot = base
    elif top is None:
        top = bot
    elif bot is None:
        bot = top

    # 取跨列中位色，避免把取样行的残留噪点纵向拉成条纹
    top = np.median(np.asarray(top).reshape(-1, 3), axis=0) if np.asarray(top).ndim > 1 else np.asarray(top)
    bot = np.median(np.asarray(bot).reshape(-1, 3), axis=0) if np.asarray(bot).ndim > 1 else np.asarray(bot)

    h, w = y2 - y1, x2 - x1
    t = np.linspace(0, 1, h)[:, None, None]
    fill = top[None, None, :] * (1 - t) + bot[None, None, :] * t
    rng = np.random.default_rng(abs(hash((x1, y1, x2, y2))) % (2 ** 32))
    fill = fill + rng.normal(0, 2.2, (h, w, 3))

    orig = arr[y1:y2, x1:x2]
    if feather > 0:
        a = np.ones((h, w, 1), np.float32)
        f = min(feather, h // 2, w // 2)
        for i in range(f):
            v = (i + 1) / (f + 1)
            a[i, :, 0] = v
            a[-1 - i, :, 0] = v
            a[:, i, 0] = np.minimum(a[:, i, 0], v)
            a[:, -1 - i, 0] = np.minimum(a[:, -1 - i, 0], v)
        fill = fill * a + orig * (1 - a)

    arr[y1:y2, x1:x2] = np.clip(fill, 0, 255)

    if kill_dark > 0:
        reg = arr[y1:y2, x1:x2]
        dark = reg.max(axis=2) < kill_dark
        if dark.any():
            paper = 252.0
            sel = arr[arr.min(axis=2) > 245]
            if len(sel):
                paper = float(np.median(sel))
            reg[dark] = paper
        reg_img = Image.fromarray(np.clip(reg, 0, 255).astype(np.uint8)).filter(
            ImageFilter.MedianFilter(3))
        arr[y1:y2, x1:x2] = np.array(reg_img).astype(np.float32)

    return Image.fromarray(arr.astype(np.uint8))


def add_paper_texture(img, region, source_box, blur_radius=3.0):
    """把邻近干净纸张的高频纹理叠到已擦除区域（仅用于有底纹的旧版证书）。"""
    arr = np.array(img).astype(np.float32)
    x1, y1, x2, y2 = region
    sx1, sy1, sx2, sy2 = source_box
    src_img = img.crop((sx1, sy1, sx2, sy2)).convert("RGB")
    if src_img.size != (x2 - x1, y2 - y1):
        src_img = src_img.resize((x2 - x1, y2 - y1), Image.LANCZOS)
    src = np.array(src_img).astype(np.float32)
    low = np.array(src_img.filter(ImageFilter.GaussianBlur(float(blur_radius)))).astype(np.float32)
    tex = src - low
    arr[y1:y2, x1:x2] = np.clip(arr[y1:y2, x1:x2] + tex, 0, 255)
    return Image.fromarray(arr.astype(np.uint8))


# ---------------- 文字渲染（逐字排版 + 墨迹校准） ----------------
def render_line(text, font_path, size, spacing=0.0, ss=4, stroke=0, blur=0.0, digit_boost=1.0, space_px=None):
    f = ImageFont.truetype(font_path, max(1, size * ss))
    # 原票面上数字比汉字压得轻（实测汉字 0.745、数字 0.92），用 digit_boost 还原
    adv = [((space_px * ss) if (space_px is not None and ch == " ")
            else f.getlength(ch) * (digit_boost if ch.isdigit() else 1.0)) for ch in text]
    bbox = f.getbbox(text)
    pad = 12 + stroke * 2
    total = sum(adv) + spacing * ss * max(0, len(text) - 1)
    W = int(total) + pad * 2 + 4
    H = int(bbox[3] - bbox[1]) + pad * 2 + 4
    canvas = Image.new("L", (max(2, W), max(2, H)), 0)
    d = ImageDraw.Draw(canvas)
    x = float(pad)
    for ch, a in zip(text, adv):
        d.text((x, pad - bbox[1]), ch, font=f, fill=255, stroke_width=stroke, stroke_fill=255)
        x += a + spacing * ss
    arr = np.array(canvas)
    ys, xs = np.where(arr > 32)
    if len(ys) == 0:
        return canvas, 0, 0
    m = canvas.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    if blur > 0:
        m = m.filter(ImageFilter.GaussianBlur(blur))
        a = np.array(m)
        a[a < 10] = 0                     # 清掉羽化残留，避免贴图出现浅灰方框
        m = Image.fromarray(a)
    return m, m.width, m.height


def fit_size(text, font_path, target_h, ss=2, spacing=0.0):
    lo, hi, best = 6, 90, 6
    while lo <= hi:
        mid = (lo + hi) // 2
        _, _, h4 = render_line(text, font_path, mid, spacing, ss=ss)
        if h4 / float(ss) <= target_h + 0.25:
            best, lo = mid, mid + 1
        else:
            hi = mid - 1
    return best


def solve_spacing(text, font_path, size, target_w, ss=4, stroke=0):
    n = len(text)
    if n < 2:
        return 0.0
    sp = 0.0
    for _ in range(4):
        _, w4, _ = render_line(text, font_path, size, sp, ss=ss, stroke=stroke)
        sp += (target_w - w4 / float(ss)) / (n - 1)
    return sp


ADDR_BREAKS = "路街道巷号区园楼室栋层里镇乡村镇省市区县侧畔口" + "；，、。：" 


def wrap_text(text, font_path, size, max_w, prefer_break=False):
    """按像素宽度折行。prefer_break=True 时优先在地址分隔字（路/号/区/园…）之后断开"""
    f = ImageFont.truetype(font_path, size)
    lines, cur = [], ""
    for ch in text:
        if f.getlength(cur + ch) <= max_w:
            cur += ch
            continue
        cut = -1
        if prefer_break:
            # 先找标点（自然断句，不拆词）
            for i in range(len(cur) - 1, max(0, int(len(cur) * 0.95)) - 1, -1):
                if cur[i] in "，。；、：,.;:":
                    cut = i
                    break
            # 没有标点再退回地址分隔字，且只认行尾 86% 之后的
            if cut < 0:
                for i in range(len(cur) - 1, max(0, int(len(cur) * 0.86)) - 1, -1):
                    if cur[i] in ADDR_BREAKS:
                        cut = i
                        break
        if cur.endswith(("（", "(")):
            cut = len(cur) - 2
        if cut > 0:
            lines.append(cur[:cut + 1])
            cur = cur[cut + 1:] + ch
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


def paste_mask(img, mask, pos, color, alpha=1.0):
    if alpha < 1.0:
        mask = mask.point(lambda v: int(v * alpha))
    img.paste(Image.new("RGB", mask.size, color), pos, mask)
    return img


def draw_field(img, ink, text, font_path, mode="natural", color=None, limit_w=None,
               ss=4, stroke=0, blur=1.2, alpha=1.0, size=None, spacing=None, center=False,
               bottom=False, hscale=1.0, dx=0, dy=0, max_w=None, digit_boost=1.0, center_box=None):
    x0, y0, x1, y1 = ink
    th, tw = y1 - y0, x1 - x0
    if size is None:
        size = fit_size(text, font_path, th, ss=2)
    if spacing is None:
        spacing = solve_spacing(text, font_path, size, tw, ss=4) if mode == "fit_width" else 0.0
    m, _, _ = render_line(text, font_path, size, spacing, ss=ss, stroke=stroke, blur=blur, digit_boost=digit_boost)
    m = m.resize((max(1, round(m.width / ss)), max(1, round(m.height / ss))), Image.LANCZOS)
    if hscale != 1.0:
        m = m.resize((max(1, round(m.width * hscale)), max(1, m.height)), Image.LANCZOS)
    if max_w and m.width > max_w:          # 只压宽，不缩高
        m = m.resize((int(max_w), m.height), Image.LANCZOS)
    if limit_w and m.width > limit_w:
        m = m.resize((limit_w, max(1, round(m.height * limit_w / m.width))), Image.LANCZOS)
    if center:
        cb = center_box or (x0, x0 + tw)
        px = cb[0] + ((cb[1] - cb[0]) - m.width) // 2
    else:
        px = x0
    py = y0 + (th - m.height) if bottom else y0
    return paste_mask(img, m, (px + dx, py + dy), color or (24, 24, 24), alpha)


# ---------------- 条码 / 二维码 ----------------
# Code 39 标准编码：每个字符 9 个单元（5 条 4 空），1=宽单元，0=窄单元。
CODE39_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-. $/+%"
CODE39_VALUES = [
    0x034, 0x121, 0x061, 0x160, 0x031, 0x130, 0x070, 0x025, 0x124, 0x064,
    0x109, 0x049, 0x148, 0x019, 0x118, 0x058, 0x00D, 0x10C, 0x04C, 0x01C,
    0x103, 0x043, 0x142, 0x013, 0x112, 0x052, 0x007, 0x106, 0x046, 0x016,
    0x181, 0x0C1, 0x1C0, 0x091, 0x190, 0x0D0, 0x085, 0x184, 0x0C4, 0x0A8,
    0x0A2, 0x08A, 0x02A,
]
CODE39_STAR = 0x094


def render_code39_mask(text, width, height, ss=4):
    """把 Code39 文本画成 L 掩码（白色=条）。不画静区，首尾加起止符 *。"""
    data = str(text).upper()
    symbols = ["*"] + list(data) + ["*"]
    modules = []
    for si, ch in enumerate(symbols):
        if ch == "*":
            code = CODE39_STAR
        else:
            idx = CODE39_CHARS.find(ch)
            if idx < 0:
                raise RuntimeError("Code39 不支持的字符: %r" % ch)
            code = CODE39_VALUES[idx]
        for i in range(9):
            modules.append((3 if (code >> (8 - i)) & 1 else 1, i % 2 == 0))
        if si + 1 < len(symbols):
            modules.append((1, False))
    total = sum(v for v, _ in modules)
    W, H = max(1, int(width) * int(ss)), max(1, int(height) * int(ss))
    hi = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(hi)
    x = 0.0
    for v, bar in modules:
        x2 = x + v * W / float(total)
        if bar:
            a, b = int(round(x)), int(round(x2)) - 1
            if b < a:
                b = a
            d.rectangle([a, 0, b, H - 1], fill=255)
        x = x2
    return hi.resize((int(width), int(height)), Image.LANCZOS), total


def render_glyph_line(text, glyph_dir):
    """按提取的位图字形排版一整行小字；返回 L 掩码。

    与 render_bitmap_code 不同：这里是通用逐字排版，缺字形会明确报错，
    不会悄悄回退到其他字体。
    """
    text = str(text)
    meta_path = os.path.join(glyph_dir, "metrics.json")
    with open(meta_path, encoding="utf-8") as fh:
        meta = json.load(fh)
    adv = meta["advances"]
    tops = meta.get("tops", {})
    files = meta.get("files", {})
    line_h = int(meta.get("line_h", 1))
    digit_gap = float(meta.get("digit_gap", 2.0))
    visible_alpha = float(meta.get("visible_alpha", 0.38))
    items = []
    missing = []
    x = 0.0

    def glyph(ch):
        fname = files.get(ch) or ("star.png" if ch == "*" else ch + ".png")
        p = os.path.join(glyph_dir, fname)
        if ch not in adv or not os.path.exists(p):
            missing.append(ch)
            return None
        return np.array(Image.open(p).convert("L")).astype(np.float32)

    i = 0
    while i < len(text):
        ch = text[i]
        if ch == " ":
            x += float(adv[" "])
            i += 1
            continue
        if ch.isdigit():
            # 数字按可见墨迹框排布：不同宽度的数字之间保持同一个可见间隙，
            # 不能简单沿用固定字距，否则窄的 1/3/7/8 会留下明显大空隙。
            j = i
            while j < len(text) and text[j].isdigit():
                j += 1
            for d in text[i:j]:
                g = glyph(d)
                if g is None:
                    continue
                cols = np.where(g.max(axis=0) >= 255.0 * visible_alpha)[0]
                if len(cols) == 0:
                    raise RuntimeError("位图字形没有可见墨迹：%s" % d)
                hl = int(cols[0])
                hr = int(cols[-1])
                visible_w = hr + 1 - hl
                # 边界列保留足够的墨迹覆盖度，框外低透明度毛边清零，
                # 这样成品阈值下每个数字的可见左右边界都由同一规则决定。
                g[:, :hl] = 0.0
                g[:, hr + 1:] = 0.0
                px = int(round(x - hl))
                items.append((px, int(tops.get(d, 0)), g))
                x = float(px + hl + visible_w + digit_gap)
            i = j
            continue
        g = glyph(ch)
        if g is not None:
            items.append((int(round(x)), int(tops.get(ch, 0)), g))
            x += float(adv[ch])
        i += 1
    if missing:
        raise RuntimeError("位图字形缺失（%s）：%s；请补参考图后重新提取" % (glyph_dir, "".join(sorted(set(missing)))))
    if not items:
        raise RuntimeError("位图字形行为空")
    W = max(px + g.shape[1] for px, _, g in items)
    H = max(line_h, max(top + g.shape[0] for _, top, g in items))
    can = np.zeros((H, W), np.float32)
    for px, top, g in items:
        H2, W2 = g.shape
        can[top:top + H2, px:px + W2] = np.maximum(can[top:top + H2, px:px + W2], g)
    return Image.fromarray(np.clip(can, 0, 255).astype(np.uint8))


def render_pdf417(data, width, height, columns=4, security_level=4):
    import pdf417gen
    codes = pdf417gen.encode(data, columns=columns, security_level=security_level)
    grid = pdf417gen.render_image(codes, scale=1, ratio=1, padding=0).convert("L")
    bmp = grid.resize((width, height), Image.LANCZOS)
    arr = np.array(bmp).astype(np.float32)
    arr = np.clip((arr - 128.0) * 1.45 + 128.0, 0, 255)
    return Image.fromarray(arr.astype(np.uint8)), len(codes)


def hollow_star_mask(w, h, ss=1):
    """空心星号：Segoe UI Symbol 的 ✼（六瓣、中心镂空）。先生成大字再缩到目标尺寸。"""
    fp = os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts", "seguisym.ttf")
    f = ImageFont.truetype(fp, 64)
    im = Image.new("L", (160, 160), 0)
    ImageDraw.Draw(im).text((20, 20), "\u273c", font=f, fill=255)
    crop = im.crop(im.getbbox())
    crop = crop.resize((w, h), Image.LANCZOS)
    a = np.array(crop).astype(np.float32)
    a = np.clip((a - 20.0) * 1.8, 0, 255)
    return Image.fromarray(a.astype(np.uint8))


def render_bitmap_code(text, glyph_dir):
    """从参考票面提取的位图字形排版（TMZC + 0-9 + *）。

    返回 L 掩码；若字符串里有图集没有的字符，返回 None 让调用方回退到矢量字体。
    """
    text = str(text)
    meta_path = os.path.join(glyph_dir, "metrics.json")
    if not os.path.exists(meta_path):
        return None
    with open(meta_path, encoding="utf-8") as fh:
        meta = json.load(fh)
    adv = meta["advances"]
    star_on = text.startswith("*") and text.endswith("*") and len(text) >= 2
    inner = text[1:-1] if star_on else text

    def load(ch):
        name = "star" if ch == "*" else ch
        p = os.path.join(glyph_dir, name + ".png")
        if not os.path.exists(p):
            return None
        return np.array(Image.open(p).convert("L")).astype(np.float32)

    glyphs = []
    for ch in inner:
        g = load(ch)
        if g is None or ch not in adv:
            return None
        glyphs.append(g)
    star = load("star") if star_on else None
    if star_on and star is None:
        return None
    if star_on:
        boost = float(meta.get("star_boost", 1.0))
        if boost != 1.0:
            star = np.clip(star * boost, 0, 255)

    line_h = int(meta.get("line_h", 24))
    scale = float(meta.get("scale", 1280.0 / 2152.0))
    gap_l = int(meta.get("star_gap_left", 3))
    gap_r = int(meta.get("star_gap_right", 4))
    sw = star.shape[1] if star_on else 0
    x = sw + gap_l if star_on else 0.0
    positions = []
    pair_adv = meta.get("pair_advances", {})
    digit_gap = float(meta.get("digit_gap", 4.0))
    for i, (ch, g) in enumerate(zip(inner, glyphs)):
        positions.append(int(round(x)))
        if i + 1 < len(inner):
            step = pair_adv.get(inner[i:i + 2])
            if step is None:
                # 未在参考票面出现过的字符对：数字按统一的视觉间隙 4px 兜底，
                # 字母沿用单字字距，避免个别数字（尤其 2）把间距拉宽。
                step = float(g.shape[1]) + digit_gap if ch.isdigit() else adv[ch]
        else:
            step = adv[ch]
        x += step
    if not inner:
        return None
    last_end = positions[-1] + glyphs[-1].shape[1]
    right_x = last_end + gap_r if star_on else last_end
    W = right_x + sw if star_on else last_end
    target_w = meta.get("target_width")
    if star_on and target_w:
        # 参考票面同一长度编码行宽固定；把与目标宽度的差均摊到全部字符间隙。
        per = (float(target_w) - float(W)) / (len(inner) + 1)
        positions = [p + per * (i + 1) for i, p in enumerate(positions)]
        right_x = right_x + per * (len(inner) + 1)
        W = right_x + sw
    can = np.zeros((line_h, max(1, int(round(W)))), np.float32)

    def put(g, px):
        px = max(0, int(px))
        w = g.shape[1]
        h = min(g.shape[0], line_h)
        e = min(can.shape[1], px + w)
        if e > px:
            can[:h, px:e] = np.maximum(can[:h, px:e], g[:h, :e - px])

    if star_on:
        put(star, 0)
    for g, px in zip(glyphs, positions):
        put(g, px)
    if star_on:
        put(star, right_x)
    out = Image.fromarray(np.clip(can, 0, 255).astype(np.uint8))
    return out.resize((max(1, round(out.width * scale)), max(1, round(out.height * scale))),
                      Image.LANCZOS)


def render_qr(data, size, ecc=None):
    import qrcode
    if ecc == "M":
        levels = (qrcode.constants.ERROR_CORRECT_M, qrcode.constants.ERROR_CORRECT_L,
                  qrcode.constants.ERROR_CORRECT_Q, qrcode.constants.ERROR_CORRECT_H)
    else:
        levels = (qrcode.constants.ERROR_CORRECT_L, qrcode.constants.ERROR_CORRECT_M,
                  qrcode.constants.ERROR_CORRECT_Q, qrcode.constants.ERROR_CORRECT_H)
    for lvl in levels:
        qr = qrcode.QRCode(border=0, error_correction=lvl)
        qr.add_data(data)
        qr.make(fit=True)
        matrix = qr.get_matrix()
        n = len(matrix)
        scale = max(1, int(round(size / n)))
        qm = Image.new("L", (n * scale, n * scale), 255)
        d = ImageDraw.Draw(qm)
        for yy, row in enumerate(matrix):
            for xx, v in enumerate(row):
                if v:
                    d.rectangle([xx * scale, yy * scale, xx * scale + scale - 1,
                                 yy * scale + scale - 1], fill=0)
        if qm.width != size:
            qm = qm.resize((size, size), Image.LANCZOS)
            arr = np.array(qm).astype(np.float32)
            arr = np.clip((arr - 128.0) * 1.35 + 128.0, 0, 255)
            qm = Image.fromarray(arr.astype(np.uint8))
        return qm, n, lvl


# ---------------- 主流程 ----------------
def build(cfg, out_path=None, probe=False):
    tpl = Image.open(cfg["template"]).convert("RGB")
    arr0 = np.array(tpl)
    img = tpl.copy()
    W, H = tpl.size
    data = cfg.get("data", {})
    log = []

    for f in cfg["fields"]:
        key = f["key"]
        val = data.get(key)
        typ = f["type"]
        region = tuple(f["region"])

        if probe:
            b = ink_box(arr0, region)
            log.append("[probe] %-10s %s -> ink %s" % (key, region, b))
            continue
        if val in (None, ""):
            continue

        if typ == "pdf417":
            pad = f.get("pad", 4)
            img = clean_box(img, region, pad=pad)
            bc, rows = render_pdf417(val, f.get("size", [349, 39])[0], f.get("size", [349, 39])[1],
                                     f.get("columns", 4), f.get("level", 4))
            pos = tuple(f.get("pos", (region[0] + 2, region[1] + 5)))
            img.paste(Image.merge("RGB", [bc] * 3), pos)
            log.append("pdf417 rows=%d rows_px=%s" % (rows, f.get("size", [349, 39])))

        elif typ == "code39":
            val_s = str(f["format"]).format(value=val) if f.get("format") else str(val)
            pad = f.get("pad", 4)
            img = clean_box(img, region, pad=pad, row_thr=f.get("row_thr", 222.0))
            if f.get("paper_source"):
                img = add_paper_texture(img, region, f["paper_source"], f.get("texture_blur", 3.0))
            size = f.get("size", [region[2] - region[0], region[3] - region[1]])
            mask, total = render_code39_mask(val_s, int(size[0]), int(size[1]), f.get("ss", 4))
            if f.get("blur"):
                mask = mask.filter(ImageFilter.GaussianBlur(float(f["blur"])))
            col = tuple(f["color"]) if f.get("color") else ink_color(arr0, region)
            img = paste_mask(img, mask, tuple(f.get("pos", (region[0], region[1]))),
                             col, f.get("alpha", 1.0))
            log.append("code39 modules=%d text=%r size=%s" % (total, val_s, size))

        elif typ == "glyph_line":
            val_s = str(f["format"]).format(value=val) if f.get("format") else str(val)
            img = clean_box(img, region, pad=f.get("pad", 2), row_thr=f.get("row_thr", 222.0))
            if f.get("paper_source"):
                img = add_paper_texture(img, region, f["paper_source"], f.get("texture_blur", 3.0))
            mask = render_glyph_line(val_s, f["glyph_dir"])
            if f.get("blur"):
                mask = mask.filter(ImageFilter.GaussianBlur(float(f["blur"])))
            col = tuple(f["color"]) if f.get("color") else ink_color(arr0, region)
            img = paste_mask(img, mask, tuple(f.get("pos", (region[0], region[1]))),
                             col, f.get("alpha", 1.0))
            log.append("glyph_line %r width=%d" % (val_s, mask.width))

        elif typ == "qr":
            size = f.get("size", 171)
            img = clean_box(img, region, pad=f.get("pad", 1), feather=1)
            qm, n, lvl = render_qr(val, size, f.get("ecc"))
            img.paste(Image.merge("RGB", [qm] * 3), tuple(f.get("pos", (region[0], region[1]))))
            log.append("qr modules=%d ecl=%d size=%d" % (n, lvl, size))

        elif typ == "image":
            src_rgb = Image.open(val).convert("RGB")
            src = src_rgb.convert("L")
            a = np.array(src)
            mm = a < f.get("ink_thr", 200)
            ys, xs = np.where(mm)
            box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
            crop = src.crop(box)
            crop_rgb = src_rgb.crop(box)
            ratio = crop.width / float(crop.height)
            if f.get("height"):
                lh = int(f["height"])
            else:
                b = ink_box(arr0, region) or region
                area = max(1.0, float((b[2] - b[0]) * (b[3] - b[1])))
                lh = int(round((area / ratio) ** 0.5))
            lw = max(1, round(crop.width * lh / crop.height))
            sc = float(f.get("scale", 1.0))
            if sc != 1.0:
                lw, lh = max(1, int(round(lw * sc))), max(1, int(round(lh * sc)))
            cx, cy = f.get("center", ((region[0] + region[2]) // 2, (region[1] + region[3]) // 2))
            # 擦除范围随图样尺寸扩张，避免旧图样边缘露出
            half_w = max(lw // 2 + 8, (region[2] - region[0]) // 2 + 6)
            half_h = max(lh // 2 + 8, (region[3] - region[1]) // 2 + 6)
            cr = (max(0, cx - half_w), max(0, cy - half_h),
                  min(W, cx + half_w), min(H, cy + half_h))
            img = clean_box(img, cr, pad=2)
            crop = crop.resize((lw, lh), Image.LANCZOS)
            crop_rgb = crop_rgb.resize((lw, lh), Image.LANCZOS)
            if f.get("color"):
                alpha_m = Image.fromarray((255 - np.array(crop)).astype(np.uint8))
                img.paste(Image.new("RGB", crop.size, tuple(f["color"])),
                          (cx - lw // 2, cy - lh // 2), alpha_m)
            else:
                rgb = np.array(crop_rgb).astype(np.int16)
                sat = rgb.max(axis=2) - rgb.min(axis=2)
                if (sat > 25).mean() > 0.02:
                    # 彩色图样：原样贴回，不做任何灰度/透明度处理，保证颜色不变
                    img.paste(crop_rgb, (cx - lw // 2, cy - lh // 2))
                else:
                    # 单色图样：按最暗通道算覆盖率，白底透明
                    a_ch = 255 - rgb.min(axis=2)
                    alpha_m = Image.fromarray(np.clip(a_ch, 0, 255).astype(np.uint8))
                    img.paste(crop_rgb, (cx - lw // 2, cy - lh // 2), alpha_m)
            log.append("image %dx%d at (%d,%d) scale=%.2f" % (lw, lh, cx - lw // 2, cy - lh // 2, sc))

        elif typ == "text":
            ink = ink_box(arr0, region)
            if ink is None:
                log.append("!! %s 区域无墨迹，跳过" % key)
                continue
            img = clean_box(img, ink, pad=f.get("pad", 3), kill_dark=f.get("kill_dark", 0))
            font_path = f.get("font_path") or FONTS[f.get("font", "songti")]
            fsize = f.get("size")
            if fsize is None and f.get("size_ref"):
                ref = ink_box(arr0, tuple(f["size_ref"]))
                if ref:
                    fsize = fit_size("国", font_path, ref[3] - ref[1], ss=2)
            if f.get("wrap"):
                # 不缩小字号：按原墨迹高定字号，超宽就折行
                if fsize is None:
                    fsize = fit_size(str(val), font_path, ink[3] - ink[1], ss=2)
                wmax = int(f.get("wrap_w", 1000))
                gap = int(f.get("line_gap", 46))
                wcolor = tuple(f["color"]) if f.get("color") else ink_color(arr0, ink)
                lines = wrap_text(str(val), font_path, fsize, wmax, bool(f.get("prefer_break")))[:int(f.get("max_lines", 3))]
                yy = ink[1]
                for ln in lines:
                    img = draw_field(img, (ink[0], yy, ink[0] + wmax, yy + (ink[3] - ink[1])),
                                     ln, font_path, "natural",
                                     color=wcolor, size=fsize, stroke=f.get("stroke", 0),
                                     blur=f.get("blur", 1.15), alpha=f.get("alpha", 1.0),
                                     hscale=float(f.get("hscale", 1.0)),
                                     spacing=f.get("spacing"))
                    yy += gap
                log.append("text %-10s ink=%s size=%d lines=%d" % (key, ink, fsize, len(lines)))
                continue
            if f.get("bitmap_font"):
                bm = render_bitmap_code(str(val), f["bitmap_font"])
                if bm is not None:
                    col = tuple(f["color"]) if f.get("color") else ink_color(arr0, ink)
                    img = paste_mask(img, bm, (ink[0], ink[1]), col, f.get("alpha", 1.0))
                    log.append("text %-10s ink=%s bitmap" % (key, ink))
                    continue
            if f.get("hollow_stars") and str(val).startswith("*") and str(val).endswith("*"):
                inner_txt = str(val)[1:-1]
                col = ink_color(arr0, ink)
                st_w = int(f.get("star_w", 6)); st_h = int(f.get("star_h", 8)); gap = int(f.get("star_gap", 3))
                th = ink[3] - ink[1]; tw = ink[2] - ink[0]
                fsize2 = f.get("size") or fit_size(inner_txt, font_path, max(8, th - 1), ss=2)
                inner_w = max(10, tw - 2 * st_w - 2 * gap)
                sp2 = f.get("spacing")
                if sp2 is None:
                    sp2 = solve_spacing(inner_txt, font_path, fsize2, inner_w, ss=4,
                                         stroke=f.get("stroke", 0))
                img = draw_field(img, (ink[0] + st_w + gap, ink[1], ink[0] + st_w + gap + inner_w, ink[3]),
                                 inner_txt, font_path, "natural", color=col, size=fsize2, spacing=sp2,
                                 stroke=f.get("stroke", 0), blur=f.get("blur", 0.2), alpha=f.get("alpha", 1.0))
                sm = hollow_star_mask(st_w, st_h)
                img = paste_mask(img, sm, (ink[0], ink[1]), col, f.get("alpha", 1.0))
                img = paste_mask(img, sm, (ink[2] - st_w, ink[1]), col, f.get("alpha", 1.0))
                log.append("text %-10s ink=%s stars=6x8" % (key, ink))
                continue
            img = draw_field(img, ink, str(val), font_path, f.get("mode", "natural"),
                             color=tuple(f["color"]) if f.get("color") else ink_color(arr0, ink),
                             limit_w=f.get("limit_w"), stroke=f.get("stroke", 0),
                             blur=f.get("blur", 0.9), alpha=f.get("alpha", 1.0),
                               size=fsize, spacing=f.get("spacing"), center=(f.get("align") == "center"), center_box=f.get("center_box"),
                               bottom=(f.get("valign") == "bottom"),
                               hscale=float(f.get("hscale", 1.0)),
                               digit_boost=float(f.get("digit_boost", 1.0)),
                               dx=int(f.get("dx", 0)), dy=int(f.get("dy", 0)),
                               max_w=f.get("max_w"))
            log.append("text %-10s ink=%s" % (key, ink))

        elif typ == "goods":
            """商品/服务项目：多行、前缀加粗、按标点折行、可选负字距"""
            img = clean_box(img, region, pad=f.get("pad", 2))
            color = tuple(f["color"]) if f.get("color") else ink_color(arr0, ink_box(arr0, region))
            line_ink = ink_box(arr0, region)
            th = f.get("line_h", line_ink[3] - line_ink[1])
            tw = f.get("line_w", line_ink[2] - line_ink[0])
            gsize = int(f.get("size", 29))
            gsp = float(f.get("spacing", -3.0))
            limit = tw + int(f.get("limit_pad", 102))
            prefix = f.get("prefix", "")
            line_gap = int(f.get("line_gap", 43))
            max_lines = int(f.get("max_lines", 2))
            _f = ImageFont.truetype(FONTS[f.get("font", "songti")], gsize)
            # 纯按像素宽度排满：不看标点、不拆断点回退、不压缩字距
            lines, cur, wsum = [], "", 0.0
            for ch in str(val):
                cw = _f.getlength(ch) + gsp
                if cur and wsum + cw > limit:
                    lines.append(cur)
                    cur, wsum = "", 0.0
                cur += ch
                wsum += cw
            if cur:
                lines.append(cur)

            y = line_ink[1]
            for i, ln in enumerate(lines[:max_lines]):
                img = draw_field(img, (line_ink[0], y, line_ink[0] + tw, y + th), ln,
                                 FONTS[f.get("font", "songti")], "natural", color=color,
                                 size=gsize, spacing=gsp, stroke=f.get("stroke", 0),
                                 blur=f.get("blur", 0.15), alpha=f.get("alpha", 1.0),
                                 hscale=float(f.get("hscale", 1.0)))
                if i == 0 and prefix and ln.startswith(prefix):
                    psp = float(f.get("prefix_spacing", gsp))
                    # 先擦掉底层按正文间距画出的前缀，否则旧字形会从新字距的空隙里透出来
                    bp, _, _ = render_line(prefix, FONTS[f.get("font", "songti")], gsize, gsp,
                                           ss=4, stroke=0, blur=0.0)
                    base_w = int(round(bp.width / 4.0))
                    img = clean_box(img, (line_ink[0], y, line_ink[0] + base_w + 1, y + th),
                                    pad=1, feather=1)
                    mp, _, _ = render_line(prefix, FONTS[f.get("font", "songti")], gsize, psp,
                                           ss=4, stroke=f.get("prefix_stroke", 2),
                                           blur=f.get("blur", 0.15),
                                           space_px=f.get("prefix_space_px"))
                    mp = mp.resize((max(1, round(mp.width / 4 * float(f.get("hscale", 1.0)))),
                                    max(1, round(mp.height / 4))), Image.LANCZOS)
                    img = paste_mask(img, mp, (line_ink[0], y), color, 1.0)
                y += line_gap
            log.append("goods size=%d sp=%.1f lines=%d" % (gsize, gsp, len(lines)))

    if probe:
        return None, log

    out = out_path or cfg.get("output", "out.jpg")
    if str(out).lower().endswith(".png"):
        img.save(out)
    else:
        img.save(out, quality=cfg.get("quality", 90), subsampling=0)
    return img, log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--probe", action="store_true", help="只探测各字段墨迹框，不生成")
    a = ap.parse_args()
    cfg = json.load(open(a.config, encoding="utf-8"))
    img, log = build(cfg, a.out, a.probe)
    if a.probe:
        print("\n".join(log))
        return
    print("saved", a.out or cfg.get("output"))
    for l in log:
        print("   ", l)


if __name__ == "__main__":
    main()
