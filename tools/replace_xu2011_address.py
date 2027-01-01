# -*- coding: utf-8 -*-
"""许瑞表旧版样本第六区域：把“注册地址”改为参考票面 4570381 的地址。

只替换“注册地址”右侧的地址内容，左侧标签保持原票面像素。
版位直接按原底版和参考票面实测结果写死，单行绘制，禁止自动换行或重排。
这是 4570381 专用链路的一步，不是通用自动模板；许瑞表 V2 的模板配置
仅覆盖区域一/二并标记 partial，其余区域按 replace_xu2011_* 链路处理。
"""
import argparse
import os
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from replace_xu2011_goods import LABEL_FONT, PREVIEW_DIR, text_mask
from replace_xu2011_logo import clean_old_logo
from replace_xu2011_registrant import paste_print_alpha

DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_xu2011_registrant4570381.png")
DEFAULT_REF = r"E:\BaiduSyncdisk\1抖音经销商原版资料\赖茅\4570381.png"
DEFAULT_OUT = os.path.join(ROOT, "assets", "cert", "out_xu2011_address4570381.png")

ADDRESS = "贵州省贵阳市外环东路东山巷 4 号"
# 原底版地址值墨迹 x=584..1474、y=3447..3507（891×61）；参考票面地址值
# x=193..501、宽 309px，按版面比例 3.041 放大后宽约 940px、高约 56px。
# 固定版位准备：x=584, y=3447, w=940, h=61；不随地址长度换行或重算。
# 左边界与注册人值“中”字的实测墨迹起点对齐到 x=579（框起点 578，宋体“贵”首墨入框 1px）。
TEXT_BOX = (578, 3447, 940, 61)
FONT_SIZE = 64
STROKE = 0
CLEAN_REGION = (560, 3420, 1580, 3530)
TEXTURE_SOURCE = (560, 3535, 1580, 3645)


def build_preview(base_path, out_path):
    base = Image.open(base_path).convert("RGB")
    out = clean_old_logo(
        base, CLEAN_REGION, TEXTURE_SOURCE,
        sigma=20.0, feather=20, tex_blur=10.0,
        nx=64, ny=42, iters=6000,
    )
    x, y, w, h = TEXT_BOX
    mask = text_mask(ADDRESS, r"C:\Windows\Fonts\simsun.ttc", FONT_SIZE, w, h, STROKE)
    paste_print_alpha(out, mask, x, y, w, h)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out.save(out_path)
    return base, out


def make_contact_sheet(base, out, ref_path, sheet_path):
    ref = Image.open(ref_path).convert("RGB")
    ref_crop = ref.crop((40, 1150, 650, 1235)).resize((1100, 153), Image.LANCZOS)
    base_crop = base.crop((150, 3400, 1800, 3550))
    out_crop = out.crop((150, 3400, 1800, 3550))
    base_crop = base_crop.resize(
        (1100, round(base_crop.height * 1100 / base_crop.width)), Image.LANCZOS
    )
    out_crop = out_crop.resize(
        (1100, round(out_crop.height * 1100 / out_crop.width)), Image.LANCZOS
    )

    label_font = ImageFont.truetype(LABEL_FONT, 24)
    rows = [
        ("参考票面 4570381 注册地址", ref_crop),
        ("改前：浙江省杭州市沈半路439号1幢", base_crop),
        ("改后：贵州省贵阳市外环东路东山巷 4 号", out_crop),
    ]
    width = 1140
    height = 12 + sum(38 + im.height + 14 for _, im in rows)
    sheet = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(sheet)
    y = 10
    for label, im in rows:
        draw.text((18, y), label, font=label_font, fill=(20, 20, 20))
        y += 34
        sheet.paste(im, (20, y))
        y += im.height + 14
    sheet.save(sheet_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--ref", default=DEFAULT_REF)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument(
        "--sheet",
        default=os.path.join(PREVIEW_DIR, "compare_address_4570381.png"),
    )
    args = ap.parse_args()

    base, out = build_preview(args.base, args.out)
    make_contact_sheet(base, out, args.ref, args.sheet)
    print("saved:", args.out)
    print("size:", out.size, out.mode)
    print("sheet:", args.sheet)


if __name__ == "__main__":
    main()
