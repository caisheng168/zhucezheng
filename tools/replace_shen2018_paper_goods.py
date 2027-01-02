# -*- coding: utf-8 -*-
"""替换申长雨 2018 版【纸质版】区域7：商品/服务项目正文 + “第 XX 类”数字。

区域7有两套完全不同的字体，必须分开处理：
1. 行首“第 XX 类：”是加粗小号前缀：只改数字 1-45，数字从纸质票面前缀提取
   （glyphs_bodyprefix，当前 3/4/5；缺字直接报错），保留“第”、大空格、“类：”原像素。
2. 冒号后的商品/服务正文是单独一种宋体：测量原票正文约 48px、字距 -1px，
   用系统宋体匹配排版并叠加打印质感，不能使用前缀字形或标题数字字形。

样本数据：注册号 76915744（赖茅），国际分类 33，官方核定商品来自旧库记录
assets/cert/shenchangyu_2018_paper/reg_76915744_old.json。正文只支持本版式两行；
官方列表超过两行容纳范围时明确报错，等补齐更多版式信息后再扩展。
"""
import argparse
import json
import os
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from replace_xu2011_logo import clean_old_logo
from replace_xu2011_registrant import paste_print_alpha

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region6.png")
DEFAULT_OUT = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region7.png")
DEFAULT_RECORD = os.path.join(PREVIEW, "reg_76915744_old.json")
GLYPH_DIR = os.path.join(PREVIEW, "glyphs_bodyprefix")
BODY_FONT = r"C:\Windows\Fonts\simsun.ttc"

# 前缀：只清数字 43 的区域；两边“第”“类：”保留原像素。
# 清理框给旧数字留出 8px 左右的安全边，并配合很小的羽化值，避免旧笔画从边缘
# 半透明残留形成重影；纸纹来源取正下方空白纸带。
PREFIX_CLEAN = (250, 1892, 312, 1942)
PREFIX_TEXTURE = (250, 2040, 312, 2090)
PREFIX_DIGIT_TOP = 1900
PREFIX_SLOT_CENTERS_TWO = (269.5, 291.5)
PREFIX_SLOT_CENTER_SINGLE = 280.5
PREFIX_INK_COLOR = (18, 18, 17)
PREFIX_PRINT = {
    "seed": 20270207,
    "blur": 0.16,
    "gamma": 0.93,
    "opacity": 0.97,
    "halo": 0.012,
    "edge": 0.025,
    "grain_strength": 0.08,
    "noise_strength": 0.02,
    "lowfreq_strength": 0.025,
}

# 正文：两行各自清理；第二行从左侧版心起排，与参考票一致。
# 清理框扩大到旧字四周至少 8-16px，羽化只留 2px；纸纹来源避开原正文行。
LINE1_CLEAN = (390, 1878, 2350, 1952)
LINE1_TEXTURE = (390, 2020, 2350, 2094)
LINE2_CLEAN = (140, 1952, 2350, 2028)
LINE2_TEXTURE = (140, 2040, 2350, 2116)
BODY_FONT_SIZE = 48
BODY_SPACING = -1.0
LINE1_INK_LEFT = 423
LINE2_INK_LEFT = 200
LINE1_TEXT_ORIGIN_Y = 1891
LINE2_TEXT_ORIGIN_Y = 1964
LINE1_MAX_ADVANCE = 1880.0
LINE2_MAX_ADVANCE = 2110.0
BODY_INK_COLOR = (16, 17, 15)
BODY_PRINT = {
    "seed": 20270208,
    "blur": 0.40,
    "gamma": 0.72,
    "opacity": 0.99,
    "halo": 0.07,
    "edge": 0.06,
    "grain_strength": 0.11,
    "noise_strength": 0.03,
    "lowfreq_strength": 0.04,
}


def load_goods(record_path, class_no, goods_override=None):
    """从76915744旧库记录读取官方商品正文，并校验分类一致。"""
    rec = json.loads(open(record_path, encoding="utf-8").read())
    rec_cls = str(rec.get("intCls", "")).strip()
    if rec_cls != str(class_no):
        raise RuntimeError(
            "分类不一致：票面目标 %s 类，记录 intCls=%s，不能直接套用该记录的正文。"
            % (class_no, rec_cls or "（空）")
        )
    raw = (goods_override or rec.get("goods") or "").strip()
    if not raw:
        raise RuntimeError("官方记录缺少 goods 正文：%s" % record_path)
    # 官方 goods 形如“第  33 类  : 酒精饮料……”，只取冒号后的项目列表。
    m = re.match(r"^第\s*\d+\s*类\s*[:：]\s*(.*)$", raw, re.S)
    goods = (m.group(1) if m else raw).strip()
    if not goods:
        raise RuntimeError("官方 goods 正文解析为空：%s" % record_path)
    return rec, goods


def ensure_digits(text):
    glyphs = {}
    missing = []
    for ch in text:
        p = os.path.join(GLYPH_DIR, ch + ".png")
        if not os.path.exists(p):
            missing.append(ch)
        else:
            glyphs[ch] = Image.open(p).convert("L")
    if missing:
        raise RuntimeError(
            "正文前缀位图字形缺失：%s；请补对应清晰参考票后运行 "
            "tools/extract_shen2018_paper_bodyprefix_glyphs.py（不用系统字体补齐）。"
            % "".join(missing)
        )
    return glyphs


def wrap_goods(text, font, spacing, line1_max, line2_max):
    """按第一行版心贪心折行，优先在最近的分号处断行；本版式只允许两行。"""
    text = text.strip()
    if not text:
        raise RuntimeError("商品正文为空")

    def adv(ch):
        return float(font.getlength(ch)) + spacing

    total = 0.0
    cut = 0
    last_sep = None
    for i, ch in enumerate(text):
        w = adv(ch)
        if cut > 0 and total + w > line1_max:
            break
        total += w
        cut = i + 1
        if ch in "；;。":
            last_sep = cut
    if cut <= 0:
        raise RuntimeError("第一行无法容纳任何字符")
    if cut < len(text) and last_sep is not None and last_sep >= max(1, cut - 12):
        cut = last_sep
    line1, line2 = text[:cut], text[cut:]
    w2 = sum(adv(ch) for ch in line2)
    if w2 > line2_max:
        raise RuntimeError(
            "官方正文超过本版式两行容量（第二行需要 %.1fpx > %.1fpx）；"
            "需要更多行版式或分页参考后再扩展。" % (w2, line2_max)
        )
    return line1, line2


def render_line_mask(text, font_path, size, spacing):
    """把一行逐字排入 mask，返回 (tight_mask, offset_x, offset_y)。

    offset_x/y 是紧框相对本行文字原点的偏移；这样纵轴可以按字体原点对齐，
    不会因为该行是否含（括号）等高笔画而改变整行的基线。
    """
    font = ImageFont.truetype(font_path, size)
    pad = 80
    advances = [float(font.getlength(ch)) + spacing for ch in text]
    total_w = sum(advances)
    canvas = Image.new("L", (int(size * 2 + pad * 2 + total_w + 80), size * 2 + pad * 2 + 80), 0)
    draw = ImageDraw.Draw(canvas)
    x = float(pad)
    y = float(pad)
    for ch, adv in zip(text, advances):
        draw.text((x, y), ch, font=font, fill=255)
        x += adv
    bbox = canvas.getbbox()
    if bbox is None:
        raise RuntimeError("文字渲染为空：%r" % text)
    mask = canvas.crop(bbox)
    return mask, bbox[0] - pad, bbox[1] - pad


def build(base_path=DEFAULT_BASE, out_path=DEFAULT_OUT, record_path=DEFAULT_RECORD,
          class_no="33", goods_override=None):
    rec, goods = load_goods(record_path, class_no, goods_override)
    class_str = str(int(class_no))
    if not class_str.isdigit() or not (1 <= int(class_str) <= 45):
        raise RuntimeError("国际分类只能是 1-45，收到：%r" % class_no)
    digits = class_str
    if len(digits) not in (1, 2):
        raise RuntimeError("国际分类只允许一位或两位：%r" % class_no)
    glyphs = ensure_digits(digits)
    if not os.path.exists(BODY_FONT):
        raise RuntimeError("正文宋体字体不存在：%s" % BODY_FONT)

    font = ImageFont.truetype(BODY_FONT, BODY_FONT_SIZE)
    line1, line2 = wrap_goods(goods, font, BODY_SPACING, LINE1_MAX_ADVANCE, LINE2_MAX_ADVANCE)
    mask1, offx1, offy1 = render_line_mask(line1, BODY_FONT, BODY_FONT_SIZE, BODY_SPACING)
    mask2, offx2, offy2 = render_line_mask(line2, BODY_FONT, BODY_FONT_SIZE, BODY_SPACING)

    base = Image.open(base_path).convert("RGB")
    # 羽化值必须远小于清理框相对旧墨迹的安全边，否则原笔画边缘会以半透明
    # 状态留在新字下面，出现“重影/粘连”。这里只保留 1-2px 的边界平滑。
    out = clean_old_logo(
        base, PREFIX_CLEAN, PREFIX_TEXTURE,
        sigma=10.0, feather=1, tex_blur=6.0, nx=40, ny=32, iters=4000,
    )
    out = clean_old_logo(
        out, LINE1_CLEAN, LINE1_TEXTURE,
        sigma=20.0, feather=2, tex_blur=10.0, nx=64, ny=36, iters=5000,
    )
    out = clean_old_logo(
        out, LINE2_CLEAN, LINE2_TEXTURE,
        sigma=20.0, feather=2, tex_blur=10.0, nx=64, ny=36, iters=5000,
    )

    centers = PREFIX_SLOT_CENTERS_TWO if len(digits) == 2 else (PREFIX_SLOT_CENTER_SINGLE,)
    prefix_placements = []
    for ch, center in zip(digits, centers):
        mask = glyphs[ch]
        x = int(round(center - mask.width / 2.0))
        y = PREFIX_DIGIT_TOP
        paste_print_alpha(
            out, mask, x, y, mask.width, mask.height,
            seed=PREFIX_PRINT["seed"], blur=PREFIX_PRINT["blur"], gamma=PREFIX_PRINT["gamma"],
            opacity=PREFIX_PRINT["opacity"], halo=PREFIX_PRINT["halo"], edge=PREFIX_PRINT["edge"],
            grain_strength=PREFIX_PRINT["grain_strength"], noise_strength=PREFIX_PRINT["noise_strength"],
            lowfreq_strength=PREFIX_PRINT["lowfreq_strength"], ink_color=PREFIX_INK_COLOR,
        )
        prefix_placements.append({"digit": ch, "center_x": center, "position": [x, y],
                                  "size": [mask.width, mask.height]})

    # 正文开头的墨迹左缘与参考票对齐；纵轴按字体原点（基线）对齐。
    x1 = LINE1_INK_LEFT
    y1 = LINE1_TEXT_ORIGIN_Y + offy1
    x2 = LINE2_INK_LEFT
    y2 = LINE2_TEXT_ORIGIN_Y + offy2
    paste_print_alpha(
        out, mask1, x1, y1, mask1.width, mask1.height,
        seed=BODY_PRINT["seed"], blur=BODY_PRINT["blur"], gamma=BODY_PRINT["gamma"],
        opacity=BODY_PRINT["opacity"], halo=BODY_PRINT["halo"], edge=BODY_PRINT["edge"],
        grain_strength=BODY_PRINT["grain_strength"], noise_strength=BODY_PRINT["noise_strength"],
        lowfreq_strength=BODY_PRINT["lowfreq_strength"], ink_color=BODY_INK_COLOR,
    )
    paste_print_alpha(
        out, mask2, x2, y2, mask2.width, mask2.height,
        seed=BODY_PRINT["seed"], blur=BODY_PRINT["blur"], gamma=BODY_PRINT["gamma"],
        opacity=BODY_PRINT["opacity"], halo=BODY_PRINT["halo"], edge=BODY_PRINT["edge"],
        grain_strength=BODY_PRINT["grain_strength"], noise_strength=BODY_PRINT["noise_strength"],
        lowfreq_strength=BODY_PRINT["lowfreq_strength"], ink_color=BODY_INK_COLOR,
    )
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out.save(out_path)

    # 只允许改动区域7相关清理块；前缀中文、类字、冒号、页码、边框必须保持原像素。
    a0 = np.array(base, dtype=np.int16)
    a1 = np.array(out, dtype=np.int16)
    diff = np.max(np.abs(a0 - a1), axis=2) > 0
    allowed = np.zeros(diff.shape, dtype=bool)
    for x1c, y1c, x2c, y2c in (PREFIX_CLEAN, LINE1_CLEAN, LINE2_CLEAN):
        allowed[y1c:y2c, x1c:x2c] = True
    bad = diff & ~allowed
    if bad.any():
        ys, xs = np.where(bad)
        raise RuntimeError(
            "区域7外出现改动：bbox=(%d,%d,%d,%d)，请检查清理框和预览。"
            % (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        )
    # 核对标题/前缀中文没有误改。
    for name, (x1c, y1c, x2c, y2c) in {
        "第": (188, 1884, 250, 1940),
        "类": (313, 1884, 366, 1940),
        "冒号": (366, 1884, 382, 1940),
    }.items():
        if (a0[y1c:y2c, x1c:x2c] != a1[y1c:y2c, x1c:x2c]).any():
            raise RuntimeError("区域7前缀保留项被误改：%s" % name)
    ys, xs = np.where(diff)
    diff_bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None

    # 参考/改前/改后对照与整页预览
    preview = out.copy()
    preview.thumbnail((1280, 1760), Image.LANCZOS)
    preview.save(os.path.join(PREVIEW, "full_region7_preview.jpg"), quality=92)
    box = (120, 1850, 2360, 2040)
    views = [("before: region6 output", base), ("after: region7 rebuilt", out)]
    width = 1320
    row_h = round((box[3] - box[1]) * width / (box[2] - box[0]))
    sheet = Image.new("RGB", (width + 40, len(views) * (row_h + 44) + 10), "white")
    dr = ImageDraw.Draw(sheet)
    lf = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", 24)
    y = 6
    for label, img in views:
        dr.text((12, y), label, font=lf, fill="black")
        y += 34
        crop = img.crop(box).resize((width, row_h), Image.LANCZOS)
        sheet.paste(crop, (20, y))
        y += row_h + 10
    sheet.save(os.path.join(PREVIEW, "compare_goods_76915744.png"))

    record = {
        "region_id": 7,
        "reg_no": rec.get("regNum", "76915744"),
        "tm_name": rec.get("tmName", "赖茅"),
        "class_no": int(class_str),
        "goods_source": rec.get("goods", "").strip(),
        "goods_text": goods,
        "line1": line1,
        "line2": line2,
        "body_font": BODY_FONT,
        "body_font_size": BODY_FONT_SIZE,
        "body_spacing": BODY_SPACING,
        "body_line_origins": [[LINE1_INK_LEFT, LINE1_TEXT_ORIGIN_Y],
                              [LINE2_INK_LEFT, LINE2_TEXT_ORIGIN_Y]],
        "body_positions": [[x1, y1, mask1.width, mask1.height],
                           [x2, y2, mask2.width, mask2.height]],
        "body_print_texture": BODY_PRINT,
        "prefix_digits": digits,
        "prefix_placements": prefix_placements,
        "prefix_print_texture": PREFIX_PRINT,
        "prefix_glyph_dir": "glyphs_bodyprefix",
        "prefix_missing_digits": [d for d in "0123456789"
                                  if not os.path.exists(os.path.join(GLYPH_DIR, d + ".png"))],
        "clean_boxes": {"prefix": list(PREFIX_CLEAN), "line1": list(LINE1_CLEAN),
                        "line2": list(LINE2_CLEAN)},
        "diff_bbox": diff_bbox,
        "note": "区域7前缀仅换数字、正文按匹配宋体重排；第/类/冒号保持原像素。"
                "前缀加粗小号字形、标题国际分类大数字、正文宋体三者分开，不混用。",
    }
    with open(os.path.join(PREVIEW, "goods_76915744_provenance.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)

    return out, record, base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--record", default=DEFAULT_RECORD)
    ap.add_argument("--class-no", default="33")
    ap.add_argument("--goods", default=None)
    args = ap.parse_args()
    out, rec, base = build(args.base, args.out, args.record, args.class_no, args.goods)
    print("saved:", args.out, "size:", out.size)
    print("class:", rec["class_no"], "lines:", len([rec["line1"], rec["line2"]]))
    print("line1:", rec["line1"])
    print("line2:", rec["line2"])
    print("prefix placements:", rec["prefix_placements"])
    print("body positions:", rec["body_positions"])
    print("diff bbox:", rec["diff_bbox"])


if __name__ == "__main__":
    main()
