# -*- coding: utf-8 -*-
"""提取申长雨 2018 版【纸质版】备用通道的区域14原二维码并固化版面参数。

本步只做测量与归档，不替换二维码：
- 从区域10输出读取原票面，搜索左下二维码墨迹框；
- 校验尺寸为正方形并保存 1:1 原二维码裁片；
- 写下位置/尺寸供后续替换步骤固定对齐。

固定槽位（page 2480×3507）：bbox=(215,3082,509,3376)，尺寸294×294，
即后续二维码必须在此槽位内按294×294像素重建。
"""
import argparse
import hashlib
import json
import os

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region10.png")
DEFAULT_CROP = os.path.join(PREVIEW, "qr_original_32261326.png")
DEFAULT_METRICS = os.path.join(PREVIEW, "qr_area_metrics.json")

SEARCH_REGION = (190, 3076, 540, 3390)
FIXED_BBOX = (215, 3082, 509, 3376)
FIXED_POS = (215, 3082)
FIXED_SIZE = (294, 294)
INK_THR = 100


def detect_qr_bbox(gray):
    x0, y0, x1, y1 = SEARCH_REGION
    mask = gray[y0:y1, x0:x1] < INK_THR
    ys, xs = np.where(mask)
    if not len(xs):
        raise RuntimeError("原二维码搜索区未检测到墨迹")
    return (int(x0 + xs.min()), int(y0 + ys.min()),
            int(x0 + xs.max()) + 1, int(y0 + ys.max()) + 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--crop", default=DEFAULT_CROP)
    ap.add_argument("--metrics", default=DEFAULT_METRICS)
    args = ap.parse_args()

    img = Image.open(args.base).convert("RGB")
    gray = np.array(img.convert("L"))
    detected = detect_qr_bbox(gray)
    if detected != FIXED_BBOX:
        raise RuntimeError(
            "原二维码实测框 %s 与固定槽位 %s 不一致，请重新核对底版。" % (detected, FIXED_BBOX)
        )
    w = FIXED_BBOX[2] - FIXED_BBOX[0]
    h = FIXED_BBOX[3] - FIXED_BBOX[1]
    if (w, h) != FIXED_SIZE:
        raise RuntimeError("原二维码不是固定正方形尺寸：%dx%d" % (w, h))

    crop = img.crop(FIXED_BBOX)
    os.makedirs(os.path.dirname(args.crop), exist_ok=True)
    crop.save(args.crop)
    record = {
        "region_id": 14,
        "source_page": os.path.relpath(args.base, ROOT).replace("\\", "/"),
        "page_size": list(img.size),
        "search_region": list(SEARCH_REGION),
        "ink_threshold": INK_THR,
        "original_bbox": list(FIXED_BBOX),
        "position": list(FIXED_POS),
        "size": list(FIXED_SIZE),
        "module_pitch_hint": 6,
        "crop_file": os.path.relpath(args.crop, ROOT).replace("\\", "/"),
        "crop_sha256": hashlib.sha256(open(args.crop, "rb").read()).hexdigest(),
        "fixed_slot": {
            "position": list(FIXED_POS),
            "size": list(FIXED_SIZE),
            "note": "后续二维码替换必须严格使用此位置和294×294尺寸；原二维码裁片仅作对齐参考。",
        },
        "note": "本步只提取原二维码区域并固化槽位，不修改任何票面像素；原二维码内容未识别。",
    }
    with open(args.metrics, "w", encoding="utf-8") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)
    print("saved crop:", args.crop, "size:", crop.size)
    print("detected bbox:", detected, "fixed slot:", FIXED_POS, FIXED_SIZE)
    print("saved metrics:", args.metrics)


if __name__ == "__main__":
    main()
