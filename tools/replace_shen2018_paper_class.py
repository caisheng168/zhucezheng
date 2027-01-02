# -*- coding: utf-8 -*-
"""替换申长雨 2018 版【纸质版】备用通道区域6：标题中的国际分类数字。

输入为区域5输出，默认把标题中的 ``43`` 改为 ``33``；只清理并重贴数字，
保留“核定使用商品/服务项目（国际分类：”和右括号“）”的原像素。
数字全部来自2018纸质票面标题字形（glyphs_class），不使用系统字体。
两位数字使用原票面数字4/3的墨迹中心（1260.5、1290.5）；一位数字使用
第一槽中心1260.5，保留冒号后自然留白并使右括号前间距均衡；缺字直接报错。
本脚本是纸质版专用样张管线的一步，不修改原电子版模板。
"""
import argparse
import hashlib
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from cert_gen import paste_textured_mask
from replace_xu2011_logo import clean_old_logo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region5.png")
DEFAULT_OUT = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region6.png")
GLYPH_DIR = os.path.join(PREVIEW, "glyphs_class")
DEFAULT_CLASS = "33"

# 仅覆盖原数字43的墨迹及两侧小留白；冒号(1193..1203)、右括号(1322..1341)不动。
CLEAN_REGION = (1238, 1783, 1314, 1844)
TEXTURE_SOURCE = (1540, 1783, 1616, 1844)  # 与清理区同尺寸的纯空白纸面
DIGIT_TOP = 1793
SLOT_CENTERS = {
    1: (1260.5,),
    2: (1260.5, 1290.5),
}
# 字形本身已带票面扫描的灰度/边缘；这里只叠加轻微墨层不匀，避免二次
# 模糊把数字印得比原版浅。颜色/参数按原票面数字3的墨量与 p90/p99 灰度校准。
INK_COLOR = (18, 18, 17)
PRINT_PARAMS = {
    "seed": 20270206,
    "blur": 0.18,
    "gamma": 0.92,
    "opacity": 1.0,
    "halo": 0.012,
    "edge": 0.025,
    "grain_strength": 0.08,
    "noise_strength": 0.02,
    "lowfreq_strength": 0.025,
}


def class_digits(class_no):
    text = str(class_no).strip()
    if not text.isdigit() or not (1 <= int(text) <= 45):
        raise ValueError("国际分类必须是1-45的整数: %r" % (class_no,))
    return text


def _glyph_mask(glyph_dir, digit):
    path = os.path.join(glyph_dir, digit + ".png")
    if not os.path.exists(path):
        raise RuntimeError("位图字形缺失：%s（不会用系统字体补齐）" % path)
    return Image.open(path).convert("L")


def replace_class(base, class_no, glyph_dir=GLYPH_DIR):
    digits = class_digits(class_no)
    if len(digits) not in SLOT_CENTERS:
        raise RuntimeError("分类数字只支持1位或2位: %r" % digits)
    out = clean_old_logo(
        base, CLEAN_REGION, TEXTURE_SOURCE,
        sigma=8.0, feather=5, tex_blur=8.0, nx=32, ny=24, iters=4000,
    )
    placements = []
    for digit, center in zip(digits, SLOT_CENTERS[len(digits)]):
        mask = _glyph_mask(glyph_dir, digit)
        x = int(round(center - mask.width / 2.0))
        paste_textured_mask(out, mask, x, DIGIT_TOP, INK_COLOR, **PRINT_PARAMS)
        placements.append({"digit": digit, "center_x": center, "position": [x, DIGIT_TOP],
                           "size": [mask.width, mask.height]})
    return out, placements, digits


def _sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--class-no", default=DEFAULT_CLASS)
    args = ap.parse_args()
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    base = Image.open(args.base).convert("RGB")
    out, placements, digits = replace_class(base, args.class_no)
    out.save(args.out)

    # 预览：完整图 + 标题数字局部前后对照
    prev = out.copy()
    prev.thumbnail((1280, 1760), Image.LANCZOS)
    prev.save(os.path.join(PREVIEW, "full_region6_preview.jpg"), quality=92)

    box = (1140, 1768, 1375, 1860)
    views = [("before: region5 output", base), ("after: class %s" % digits, out)]
    width = 1200
    row_h = round((box[3] - box[1]) * width / (box[2] - box[0]))
    sheet = Image.new("RGB", (width + 40, len(views) * (row_h + 42) + 12), "white")
    dr = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", 22)
    y = 6
    for label, img in views:
        dr.text((12, y), label, font=font, fill="black")
        y += 34
        crop = img.crop(box).resize((width, row_h), Image.LANCZOS)
        sheet.paste(crop, (20, y))
        y += row_h + 8
    sheet.save(os.path.join(PREVIEW, "compare_class33.png"))

    a0 = np.array(base, dtype=np.int16)
    a1 = np.array(out, dtype=np.int16)
    diff = np.max(np.abs(a0 - a1), axis=2)
    ys, xs = np.where(diff > 0)
    record = {
        "region_id": 6,
        "class_no": digits,
        "base": os.path.relpath(args.base, ROOT).replace("\\", "/"),
        "base_sha256": _sha256(args.base),
        "glyph_dir": os.path.relpath(GLYPH_DIR, ROOT).replace("\\", "/"),
        "clean_region": list(CLEAN_REGION),
        "texture_source": list(TEXTURE_SOURCE),
        "digit_top": DIGIT_TOP,
        "slot_centers": {str(k): list(v) for k, v in SLOT_CENTERS.items()},
        "placements": placements,
        "ink_color": list(INK_COLOR),
        "print_texture": PRINT_PARAMS,
        "diff_bbox": [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None,
        "note": "只替换标题中的国际分类数字，保留冒号、右括号及全部中文文字的原像素；数字来自2018纸质票面标题位图字形。两位数字按原票面两个数字中心固定槽位，一位数字使用第一槽中心。",
    }
    with open(os.path.join(PREVIEW, "class_provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)

    print("saved:", args.out)
    print("size:", out.size, "class:", digits)
    print("placements:", placements)
    print("diff bbox:", record["diff_bbox"])


if __name__ == "__main__":
    main()
