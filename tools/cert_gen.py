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

软件化接口备注
  - 主函数 ``build(cfg, out_path=None, probe=False)`` 可被服务层/专用管线直接调用，
    不依赖命令行；它只负责按配置渲染，不负责网络抓取或模板选择。
  - 当前字段类型由 ``SUPPORTED_FIELD_TYPES``（见 cert_config.py）登记，新增分支时
    需同步更新该清单和 docs/CERT_SOFTWARE_FRAMEWORK.md。
  - 字体默认路径指向 C:\\Windows\\Fonts（见 FONTS），发行软件时应改为资源包/可配置目录。
  - 配置若声明 ``generation_scope=partial``，通用入口会在调用前拦截；专用管线可作为
    中间渲染步骤显式调用，但不能当成完整证书直接交付。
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


def clean_box(img, box, pad=3, feather=2, kill_dark=0, row_thr=222.0, noise_sigma=2.2):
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
    if noise_sigma > 0:
        rng = np.random.default_rng(abs(hash((x1, y1, x2, y2))) % (2 ** 32))
        fill = fill + rng.normal(0, float(noise_sigma), (h, w, 3))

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


def add_paper_texture(img, region, source_box, blur_radius=3.0, feather=4.0):
    """把邻近干净纸张的高频纹理叠到已擦除区域（仅用于有底纹的旧版证书）。

    只在区域内部叠加真实纸纹，边缘做渐变羽化，避免修补块出现矩形噪声影子。
    """
    arr = np.array(img).astype(np.float32)
    x1, y1, x2, y2 = region
    sx1, sy1, sx2, sy2 = source_box
    w, h = x2 - x1, y2 - y1
    src_img = img.crop((sx1, sy1, sx2, sy2)).convert("RGB")
    if src_img.size != (w, h):
        src_img = src_img.resize((w, h), Image.LANCZOS)
    src = np.array(src_img).astype(np.float32)
    low = np.array(src_img.filter(ImageFilter.GaussianBlur(float(blur_radius)))).astype(np.float32)
    tex = src - low
    yy, xx = np.ogrid[:h, :w]
    f = max(0, min(int(round(feather)), h // 2, w // 2))
    if f > 0:
        d = np.minimum.reduce([
            np.broadcast_to(yy + 1, (h, w)),
            np.broadcast_to(h - yy, (h, w)),
            np.broadcast_to(xx + 1, (h, w)),
            np.broadcast_to(w - xx, (h, w)),
        ]).astype(np.float32)
        a = np.clip(d / float(f), 0.0, 1.0)[..., None]
    else:
        a = 1.0
    arr[y1:y2, x1:x2] = np.clip(arr[y1:y2, x1:x2] + tex * a, 0, 255)
    return Image.fromarray(arr.astype(np.uint8))


def _blur_l(arr2d, radius):
    im = Image.fromarray(np.clip(arr2d, 0, 255).astype(np.uint8), "L")
    return np.array(im.filter(ImageFilter.GaussianBlur(float(radius)))).astype(np.float32)


def inpaint_ink_region(img, region, ink_thr=190.0, dilate=3, ink_valid_thr=205.0,
                       texture_source=None, texture_blur=3.0):
    """只擦除区域内的旧墨迹，保留周围原始纸纹；用归一化高斯扩散补纸。

    避免整块矩形重铺纸面造成的补丁/噪点影子。用于替换数字这类
    背景不需要整体清理的字段。可叠加同高度干净纸纹的高频细节。
    """
    arr = np.array(img).astype(np.float32)
    H, W = arr.shape[:2]
    x1, y1, x2, y2 = region
    x1, y1, x2, y2 = max(0, x1), max(0, y1), min(W, x2), min(H, y2)
    margin = 12
    ex1, ey1 = max(0, x1 - margin), max(0, y1 - margin)
    ex2, ey2 = min(W, x2 + margin), min(H, y2 + margin)
    crop = arr[ey1:ey2, ex1:ex2].copy()
    gray = crop[..., 0] * 0.299 + crop[..., 1] * 0.587 + crop[..., 2] * 0.114
    inside = np.zeros(gray.shape, bool)
    inside[y1 - ey1:y2 - ey1, x1 - ex1:x2 - ex1] = True
    mask = (gray < float(ink_thr)) & inside
    if dilate > 0:
        m = Image.fromarray((mask * 255).astype(np.uint8)).filter(
            ImageFilter.MaxFilter(2 * int(dilate) + 1)
        )
        mask = (np.array(m) > 0) & inside
    if not mask.any():
        return img
    # 只把干净纸面作为扩散源，排除区域内外的旧墨和条码/边框等深色像素。
    valid = (~mask) & (gray > float(ink_valid_thr))
    valid_f = valid.astype(np.float32)
    filled = np.zeros(gray.shape, bool)
    est = crop.copy()
    for radius in (4.0, 8.0, 16.0, 32.0):
        den = _blur_l(valid_f * 255.0, radius) / 255.0
        good = (~filled) & (den > 0.04) & mask
        if not good.any():
            continue
        for c in range(3):
            num = _blur_l(crop[..., c] * valid_f, radius)
            est[..., c][good] = num[good] / np.maximum(den[good], 1e-4)
        filled |= good
    if not filled[mask].all():
        fallback = crop[valid]
        med = np.median(fallback, axis=0) if len(fallback) else np.array([230.0, 228.0, 200.0])
        for c in range(3):
            est[..., c][mask & ~filled] = med[c]
    if texture_source:
        sx1, sy1, sx2, sy2 = texture_source
        src_img = img.crop((sx1, sy1, sx2, sy2)).convert("RGB")
        if src_img.size != (x2 - x1, y2 - y1):
            src_img = src_img.resize((x2 - x1, y2 - y1), Image.LANCZOS)
        src = np.array(src_img).astype(np.float32)
        low = np.array(
            src_img.filter(ImageFilter.GaussianBlur(float(texture_blur)))
        ).astype(np.float32)
        tex = src - low
        ey_slice = slice(y1 - ey1, y2 - ey1)
        ex_slice = slice(x1 - ex1, x2 - ex1)
        est[ey_slice, ex_slice] += tex
    crop = np.where(mask[..., None], est, crop)
    arr[ey1:ey2, ex1:ex2] = np.clip(crop, 0, 255)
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


def _pt_smooth_noise(shape, sigma, seed):
    """用于打印质感的固定种子中/低频噪声，范围约 [-1, 1]。"""
    rng = np.random.default_rng(int(seed))
    r = rng.normal(0.0, 1.0, shape).astype(np.float32)
    im = Image.fromarray(np.clip(r * 40.0 + 128.0, 0, 255).astype(np.uint8), "L")
    im = im.filter(ImageFilter.GaussianBlur(float(sigma)))
    return (np.asarray(im).astype(np.float32) - 128.0) / 40.0


def paste_textured_mask(img, mask, x, y, color=None, seed=20270102, blur=0.45,
                        gamma=0.86, opacity=0.96, halo=0.05, edge=0.10,
                        grain_strength=0.20, noise_strength=0.06,
                        lowfreq_strength=0.075):
    """把条码/线条遮罩按印刷墨层压到纸面：纸纹调制、细颗粒、墨色不匀、
    轻微吸收边，同时保持条码模块的边界和可解码性。"""
    w, h = mask.size
    bg = np.asarray(img.crop((x, y, x + w, y + h)).convert("RGB")).astype(np.float32)
    a0 = np.asarray(mask.filter(ImageFilter.GaussianBlur(float(blur)))).astype(np.float32) / 255.0
    a0 = np.power(a0, float(gamma))

    lum = bg.mean(axis=2)
    lum_s = np.asarray(
        Image.fromarray(np.clip(lum, 0, 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(2.0))
    ).astype(np.float32)
    paper_hp = np.clip((lum - lum_s) / 18.0, -1.0, 1.0)

    grain = _pt_smooth_noise((h, w), 0.55, int(seed) + 11)
    fine = _pt_smooth_noise((h, w), 0.25, int(seed) + 12)
    lowfreq = _pt_smooth_noise((h, w), 9.0, int(seed) + 13)

    density = float(opacity) * (
        1.0 + float(grain_strength) * paper_hp
        + float(noise_strength) * grain * 0.5
        + float(lowfreq_strength) * lowfreq
    )
    edge_a = 4.0 * a0 * (1.0 - a0)
    a_eff = a0 * (0.96 + 0.04 * fine) + float(edge) * edge_a * _pt_smooth_noise((h, w), 0.45, int(seed) + 14)
    a_eff = np.clip(a_eff * density, 0.0, 1.0)

    halo_a = np.asarray(mask.filter(ImageFilter.GaussianBlur(2.2))).astype(np.float32) / 255.0
    halo_a = np.clip(halo_a - a0, 0.0, 1.0) * float(halo)
    a_tot = np.clip(a_eff + halo_a, 0.0, 1.0)

    base_col = np.array(color if color is not None else (48, 48, 46), dtype=np.float32)
    ink = base_col[None, None, :] + (2.8 * lowfreq)[..., None] + (1.2 * grain)[..., None]
    ink = np.clip(ink, 0.0, 255.0)
    out = bg * (1.0 - a_tot[..., None]) + ink * a_tot[..., None]
    img.paste(Image.fromarray(np.clip(out, 0.0, 255.0).astype(np.uint8), "RGB"), (x, y))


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
    digit_cell = float(meta.get("digit_cell", 21.2))
    digit_align = str(meta.get("digit_align", "center"))
    kern = meta.get("kern") or {}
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
        if i > 0:
            x += float(kern.get(text[i - 1] + ch, 0.0))
        if ch == " ":
            x += float(adv[" "])
            i += 1
            continue
        if ch.isdigit():
            g = glyph(ch)
            if g is not None:
                # 原票面数字使用固定字格；窄数字在字格内居中，
                # 保留原图中 1/3/7/8 两侧应有的自然留白和字距节奏。
                cell = float(adv.get(ch, digit_cell))
                if digit_align == "left":
                    px = int(round(x))
                else:
                    px = int(round(x + (cell - g.shape[1]) / 2.0))
                items.append((px, int(tops.get(ch, 0)), g))
                x += cell
            i += 1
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
            img = clean_box(img, region, pad=pad, row_thr=f.get("row_thr", 222.0),
                            noise_sigma=0.0 if f.get("paper_source") else 2.2)
            if f.get("paper_source"):
                img = add_paper_texture(img, region, f["paper_source"], f.get("texture_blur", 3.0),
                                        f.get("texture_feather", 4.0))
            size = f.get("size", [349, 39])
            bc, rows = render_pdf417(val, int(size[0]), int(size[1]),
                                     f.get("columns", 4), f.get("level", 4))
            pos = tuple(f.get("pos", (region[0] + 2, region[1] + 5)))
            tex = f.get("print_texture")
            col = tuple(f["color"]) if f.get("color") else ink_color(arr0, region)
            if isinstance(tex, dict) and tex.get("enabled", True):
                bar_mask = Image.fromarray((255 - np.asarray(bc).astype(np.uint8)), "L")
                paste_textured_mask(
                    img, bar_mask, pos[0], pos[1], col,
                    seed=tex.get("seed", 20270102),
                    blur=tex.get("blur", 0.25),
                    gamma=tex.get("gamma", 0.92),
                    opacity=tex.get("opacity", 0.98),
                    halo=tex.get("halo", 0.03),
                    edge=tex.get("edge", 0.06),
                    grain_strength=tex.get("grain", 0.12),
                    noise_strength=tex.get("noise", 0.03),
                    lowfreq_strength=tex.get("lowfreq", 0.04),
                )
                log.append("pdf417 rows=%d rows_px=%s print_texture=on" % (rows, size))
            else:
                img.paste(Image.merge("RGB", [bc] * 3), pos)
                log.append("pdf417 rows=%d rows_px=%s" % (rows, size))

        elif typ == "code39":
            val_s = str(f["format"]).format(value=val) if f.get("format") else str(val)
            pad = f.get("pad", 4)
            img = clean_box(img, region, pad=pad, row_thr=f.get("row_thr", 222.0),
                            noise_sigma=0.0 if f.get("paper_source") else 2.2)
            if f.get("paper_source"):
                img = add_paper_texture(img, region, f["paper_source"], f.get("texture_blur", 3.0),
                                        f.get("texture_feather", 4.0))
            size = f.get("size", [region[2] - region[0], region[3] - region[1]])
            mask, total = render_code39_mask(val_s, int(size[0]), int(size[1]), f.get("ss", 4))
            col = tuple(f["color"]) if f.get("color") else ink_color(arr0, region)
            tex = f.get("print_texture")
            if isinstance(tex, dict) and tex.get("enabled", True):
                pos = tuple(f.get("pos", (region[0], region[1])))
                paste_textured_mask(
                    img, mask, pos[0], pos[1], col,
                    seed=tex.get("seed", 20270102),
                    blur=tex.get("blur", f.get("blur", 0.45)),
                    gamma=tex.get("gamma", 0.86),
                    opacity=tex.get("opacity", 0.96),
                    halo=tex.get("halo", 0.05),
                    edge=tex.get("edge", 0.10),
                    grain_strength=tex.get("grain", 0.20),
                    noise_strength=tex.get("noise", 0.06),
                    lowfreq_strength=tex.get("lowfreq", 0.075),
                )
                log.append("code39 modules=%d text=%r size=%s print_texture=on" % (total, val_s, size))
            else:
                if f.get("blur"):
                    mask = mask.filter(ImageFilter.GaussianBlur(float(f["blur"])))
                img = paste_mask(img, mask, tuple(f.get("pos", (region[0], region[1]))),
                                 col, f.get("alpha", 1.0))
                log.append("code39 modules=%d text=%r size=%s" % (total, val_s, size))

        elif typ == "glyph_line":
            val_s = str(f["format"]).format(value=val) if f.get("format") else str(val)
            if f.get("paper_mode") == "ink":
                img = inpaint_ink_region(
                    img, region,
                    ink_thr=f.get("ink_thr", 190.0),
                    dilate=f.get("ink_dilate", 3),
                    ink_valid_thr=f.get("ink_valid_thr", 205.0),
                    texture_source=f.get("ink_texture_source"),
                    texture_blur=f.get("ink_texture_blur", 3.0),
                )
            else:
                img = clean_box(img, region, pad=f.get("pad", 2), row_thr=f.get("row_thr", 222.0),
                                noise_sigma=0.0 if f.get("paper_source") else 2.2)
                if f.get("paper_source"):
                    img = add_paper_texture(img, region, f["paper_source"], f.get("texture_blur", 3.0),
                                            f.get("texture_feather", 4.0))
            mask = render_glyph_line(val_s, f["glyph_dir"])
            pos = list(f.get("pos", (region[0], region[1])))
            center_box = f.get("center_box")
            if center_box:
                # 可选的横向固定区域居中：适配不同位数的注册号，保持括号左右间距。
                pos[0] = int(round(float(center_box[0]) +
                                   (float(center_box[1]) - float(center_box[0]) - mask.width) / 2.0))
            pos = tuple(pos)
            col = tuple(f["color"]) if f.get("color") else ink_color(arr0, region)
            tex = f.get("print_texture")
            if isinstance(tex, dict) and tex.get("enabled", True):
                paste_textured_mask(
                    img, mask, pos[0], pos[1], col,
                    seed=tex.get("seed", 20270102),
                    blur=tex.get("blur", f.get("blur", 0.35)),
                    gamma=tex.get("gamma", 0.90),
                    opacity=tex.get("opacity", 0.96),
                    halo=tex.get("halo", 0.05),
                    edge=tex.get("edge", 0.08),
                    grain_strength=tex.get("grain", 0.16),
                    noise_strength=tex.get("noise", 0.04),
                    lowfreq_strength=tex.get("lowfreq", 0.06),
                )
                log.append("glyph_line %r width=%d print_texture=on" % (val_s, mask.width))
            else:
                if f.get("blur"):
                    mask = mask.filter(ImageFilter.GaussianBlur(float(f["blur"])))
                img = paste_mask(img, mask, pos, col, f.get("alpha", 1.0))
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
