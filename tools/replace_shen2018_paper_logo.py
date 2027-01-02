# -*- coding: utf-8 -*-
"""替换申长雨 2018 版【纸质版】备用通道的区域5（中央商标图样）。

当前样本：注册号 76915744（赖茅）官方横向 LOGO。
只处理中央旧“抱汁汁”LOGO 及纸面，其他区域（含区域1、3）保持像素不变。
本脚本是纸质版专用样张管线的一步；不是通用自动模板，也不修改原电子版配置。
"""
import argparse
import hashlib
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

from cert_gen import paste_textured_mask
from replace_xu2011_logo import clean_old_logo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region3.png")
DEFAULT_LOGO = os.path.join(PREVIEW, "logo_76915744.jpg")
DEFAULT_OUT = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region5.png")
DEFAULT_META = os.path.join(PREVIEW, "logo_76915744.json")

CLEAN_REGION = (920, 1180, 1560, 1510)
TEXTURE_SOURCE = (280, 1180, 920, 1510)
# 以页面内侧边框中心（x≈1250）及上下最近文字间空白的中点（y≈1323）居中。
CENTER = (1250, 1323)
TARGET_WIDTH = 540
INK_COLOR = (30, 30, 30)
PRINT_PARAMS = {
    "seed": 20270205,
    "blur": 0.35,
    "gamma": 0.92,
    "opacity": 0.97,
    "halo": 0.04,
    "edge": 0.07,
    "grain_strength": 0.12,
    "noise_strength": 0.03,
    "lowfreq_strength": 0.035,
}


def logo_alpha(path):
    """从官方图样的白底黑字图提取紧贴墨迹的 alpha。"""
    rgb = np.array(Image.open(path).convert("RGB"), dtype=np.float32)
    gray = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    bg = float(np.percentile(gray, 98))
    ink = float(np.percentile(gray, 1))
    alpha = np.clip((bg - gray) / max(1.0, bg - ink), 0.0, 1.0)
    alpha[alpha < 0.06] = 0.0
    ys, xs = np.where(alpha > 0.15)
    if not len(xs):
        raise RuntimeError("官方商标图样中没有检测到墨迹: %s" % path)
    y1, y2 = int(ys.min()), int(ys.max()) + 1
    x1, x2 = int(xs.min()), int(xs.max()) + 1
    return alpha[y1:y2, x1:x2], (x1, y1, x2, y2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--logo", default=DEFAULT_LOGO)
    ap.add_argument("--meta", default=DEFAULT_META)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--target-width", type=int, default=TARGET_WIDTH,
                    help="目标宽度；默认保持样本的540px")
    ap.add_argument("--max-height", type=int, default=0,
                    help="可选的纵向高度上限；内容过高时按比例缩小并重算宽度")
    args = ap.parse_args()
    os.makedirs(os.path.dirname(args.out), exist_ok=True)

    base = Image.open(args.base).convert("RGB")
    old = base.copy()
    alpha, src_box = logo_alpha(args.logo)
    h, w = alpha.shape
    target_w = int(args.target_width)
    target_h = int(round(h * target_w / float(w)))
    if args.max_height and target_h > args.max_height:
        target_h = int(args.max_height)
        target_w = int(round(w * target_h / float(h)))
    px = int(round(CENTER[0] - target_w / 2.0))
    py = int(round(CENTER[1] - target_h / 2.0))

    cleaned = clean_old_logo(
        base, CLEAN_REGION, TEXTURE_SOURCE,
        sigma=10.0, feather=20, tex_blur=10.0, nx=64, ny=29, iters=6000,
    )
    mask = Image.fromarray(np.uint8(np.clip(alpha, 0, 1) * 255.0 + 0.5), "L")
    mask = mask.resize((target_w, target_h), Image.LANCZOS)
    out = cleaned.copy()
    paste_textured_mask(out, mask, px, py, INK_COLOR, **PRINT_PARAMS)
    out.save(args.out)

    # 预览与对照图
    prev = out.copy()
    prev.thumbnail((1280, 1760), Image.LANCZOS)
    prev.save(os.path.join(PREVIEW, "full_region5_preview.jpg"), quality=92)

    box = (760, 1140, 1700, 1560)
    views = [("before: reference", old), ("after: region5 rebuilt", out)]
    width = 1200
    row_h = round((box[3] - box[1]) * width / (box[2] - box[0]))
    sheet = Image.new("RGB", (width + 40, len(views) * (row_h + 42) + 12), "white")
    dr = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", 24)
    y = 6
    for label, img in views:
        dr.text((12, y), label, font=font, fill="black")
        y += 34
        crop = img.crop(box).resize((width, row_h), Image.LANCZOS)
        sheet.paste(crop, (20, y))
        y += row_h + 8
    sheet.save(os.path.join(PREVIEW, "compare_logo_76915744.png"))

    meta = {}
    if os.path.exists(args.meta):
        meta = json.loads(open(args.meta, encoding="utf-8").read())
    arr0 = np.array(old, dtype=np.int16)
    arr1 = np.array(out, dtype=np.int16)
    d = np.max(np.abs(arr0 - arr1), axis=2)
    ys, xs = np.where(d > 0)
    clean_only = np.array(cleaned, dtype=np.int16)
    dc = np.max(np.abs(arr0 - clean_only), axis=2)
    cy, cx = np.where(dc > 0)
    record = {
        "region_id": 5,
        "reg_no": meta.get("reg_no", "76915744"),
        "tm_name": meta.get("tm_name", "赖茅"),
        "logo_file": os.path.relpath(args.logo, ROOT).replace("\\", "/"),
        "logo_sha256": hashlib.sha256(open(args.logo, "rb").read()).hexdigest(),
        "logo_source": meta,
        "logo_ink_bbox_in_source": list(src_box),
        "logo_cropped_size": [int(w), int(h)],
        "clean_region": list(CLEAN_REGION),
        "texture_source": list(TEXTURE_SOURCE),
        "center": list(CENTER),
        "target_size": [target_w, target_h],
        "position": [px, py],
        "ink_color": list(INK_COLOR),
        "print_texture": PRINT_PARAMS,
        "diff_bbox": [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None,
        "clean_diff_bbox": [int(cx.min()), int(cy.min()), int(cx.max()) + 1, int(cy.max()) + 1] if len(cx) else None,
        "note": "只替换区域5中央旧LOGO并清理纸面；其他区域保持原像素。官方图样来自旧库记录76915744.tmUrl；纸面低频用调和方法重建并叠加同高度空白纸纹，LOGO接入打印质感。",
    }
    with open(os.path.join(PREVIEW, "logo_76915744_provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)

    print("saved:", args.out)
    print("size:", out.size)
    print("logo target:", (target_w, target_h), "at", (px, py), "center", CENTER)
    print("diff bbox:", record["diff_bbox"], "clean diff bbox:", record["clean_diff_bbox"])


if __name__ == "__main__":
    main()
