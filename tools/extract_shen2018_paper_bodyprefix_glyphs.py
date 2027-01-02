# -*- coding: utf-8 -*-
"""提取申长雨 2018 版【纸质版】区域7正文前缀“第 XX 类：”的小号数字字形。

注意：区域7前缀“第 XX 类：”与后面的商品正文是两种字体，不能混用：
- 这里只提取前缀内的小号数字（43 中的 4/3、04 参考票 35 中的 5）；
- 标题区“国际分类：XX”的大数字见 extract_shen2018_paper_class_glyphs.py；
- 正文汉字使用单独测量匹配的宋体，不从这里取字形。

样本：区域6输出中的前缀 43；补充参考为 04_2018版_第32261327号（35 类）。
主样提供 3、4，04 参考裁片提供 5；其余数字缺失时由替换脚本直接报错，不用字体补齐。
"""
import hashlib
import json
import os

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
BASE = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region6.png")
REF04_CROP = os.path.join(PREVIEW, "refs", "04_32261327_body_prefix.png")
OUT_DIR = os.path.join(PREVIEW, "glyphs_bodyprefix")

# (来源, 裁切框) 坐标：BASE 使用底图绝对坐标；REF04_CROP 使用裁片内局部坐标。
# 裁切框刻意留出少量纸边，随后用灰度 alpha 紧贴墨迹裁切。
SOURCES = {
    "4": (BASE, "base_region6", (256, 1897, 281, 1936)),
    "3": (BASE, "base_region6", (281, 1897, 303, 1936)),
    "5": (REF04_CROP, "ref04_35class", (102, 18, 125, 54)),
}
SOURCE_DESCRIPTIONS = {
    "base_region6": "区域6输出（原票第43类前缀中的数字43）",
    "ref04_35class": "04_2018版_第32261327号_35类 高清整页，裁片 refs/04_32261327_body_prefix.png",
}
TARGET_HEIGHT = 32
WEAK_ROW_THRESHOLD = 0.15


def _alpha_from_gray(gray):
    """把扫描字形转成近似墨迹覆盖率 alpha；保留原扫描灰度和抗锯齿。"""
    arr = np.asarray(gray, dtype=np.float32)
    bg = float(np.percentile(arr, 97))
    ink = float(np.percentile(arr, 1))
    alpha = np.clip((bg - arr) / max(1.0, bg - ink), 0.0, 1.0)
    alpha[alpha < 0.08] = 0.0
    return alpha


def extract():
    os.makedirs(OUT_DIR, exist_ok=True)
    glyphs = {}
    provenance = {
        "region_id": 7,
        "purpose": "区域7正文前缀“第 XX 类：”数字字形",
        "source_note": "前缀是加粗小号字形，与标题国际分类数字、正文宋体都不是同一字体；仅从票面提取，不用系统字体。",
        "target_height": TARGET_HEIGHT,
        "weak_row_threshold": WEAK_ROW_THRESHOLD,
        "files": {},
        "missing_digits": [],
        "sources": SOURCE_DESCRIPTIONS,
    }
    for digit in "0123456789":
        if digit not in SOURCES:
            provenance["missing_digits"].append(digit)
            continue
        src, tag, box = SOURCES[digit]
        im = Image.open(src).convert("L")
        crop_box = box
        if tag == "base_region6":
            crop_box = (box[0], box[1], box[2], box[3])
        else:
            # REF04_CROP 的局部框已经写在 SOURCES 中
            crop_box = (box[0], box[1], box[2], box[3])
        crop = im.crop(crop_box)
        alpha = _alpha_from_gray(crop)
        ys, xs = np.where(alpha > 0.15)
        if not len(xs):
            raise RuntimeError("数字 %s 未检测到墨迹：%s %s" % (digit, src, crop_box))
        x1, x2 = int(xs.min()), int(xs.max()) + 1
        y1, y2 = int(ys.min()), int(ys.max()) + 1
        alpha = alpha[y1:y2, x1:x2]
        # 清理极弱上下边缘，避免缩放后高度统计漂移。
        while alpha.shape[0] > 1 and alpha[0].max() < WEAK_ROW_THRESHOLD:
            alpha = alpha[1:]
            y1 += 1
        while alpha.shape[0] > 1 and alpha[-1].max() < WEAK_ROW_THRESHOLD:
            alpha = alpha[:-1]
            y2 -= 1
        src_h, src_w = alpha.shape
        if src_h != TARGET_HEIGHT:
            new_w = max(1, int(round(src_w * TARGET_HEIGHT / float(src_h))))
            mask = Image.fromarray(np.uint8(np.clip(alpha, 0, 1) * 255.0 + 0.5), "L")
            mask = mask.resize((new_w, TARGET_HEIGHT), Image.LANCZOS)
            # 1px 级重采样后轻微锐化，保持扫描轮廓而不产生新字形。
            mask = mask.filter(ImageFilter.UnsharpMask(radius=0.5, percent=60, threshold=0))
            alpha = np.asarray(mask).astype(np.float32) / 255.0
        else:
            new_w = src_w
        out_png = os.path.join(OUT_DIR, digit + ".png")
        Image.fromarray(np.uint8(np.clip(alpha, 0, 1) * 255.0 + 0.5), "L").save(out_png)
        glyphs[digit] = {
            "file": digit + ".png",
            "width": int(alpha.shape[1]),
            "height": int(alpha.shape[0]),
            "source_crop_box": [int(crop_box[0]), int(crop_box[1]), int(crop_box[2]), int(crop_box[3])],
            "ink_bbox_in_crop": [int(x1), int(y1), int(x2), int(y2)],
            "original_ink_size": [int(src_w), int(src_h)],
            "height_aligned": True,
        }
        provenance["files"][digit] = glyphs[digit]
    metrics = {
        "region": "body_prefix",
        "glyph_dir": "glyphs_bodyprefix",
        "letter_digit_height": TARGET_HEIGHT,
        "glyphs": glyphs,
        "files": {d: v["file"] for d, v in glyphs.items()},
        "missing_digits": provenance["missing_digits"],
        "slot_centers_two_digits": [269.5, 291.5],
        "slot_center_single_digit": 280.5,
        "digit_top": 1900,
        "source_note": provenance["source_note"],
    }
    with open(os.path.join(OUT_DIR, "metrics.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=2)
    provenance["sha256"] = {
        d: hashlib.sha256(open(os.path.join(OUT_DIR, d + ".png"), "rb").read()).hexdigest()
        for d in glyphs
    }
    with open(os.path.join(OUT_DIR, "provenance.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(provenance, fh, ensure_ascii=False, indent=2)
    print("extracted body-prefix digits:", " ".join(sorted(glyphs)))
    print("missing body-prefix digits:", " ".join(provenance["missing_digits"]) or "none")
    print("saved:", OUT_DIR)


if __name__ == "__main__":
    extract()
