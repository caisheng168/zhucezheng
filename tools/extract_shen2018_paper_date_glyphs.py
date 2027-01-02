# -*- coding: utf-8 -*-
"""从申长雨 2018 版纸质版参考票日期行提取数字位图字形。

日期数字与会标题/正文的宋体数字不是同一套字形（日期为西文衬线数字），因此
从票面日期行提取位图，不使用系统字体替代。主参考 05 提供 0/1/2/6/7/9，
01 提供 8；3/4 原纸质补充票 03 扫描偏软，改用高清晰参考票 09
（2021年03月14日、2031年03月13日）同款西文衬线日期字形，保证轮廓清晰。
现有参考票日期中没有数字 5，脚本记录 missing_digits；替换时只要求目标日期
需要的字形齐全，缺失会直接报错。

输出到 assets/cert/shenchangyu_2018_paper/glyphs_date/（PNG+metrics+provenance）。
"""
import hashlib
import json
import os
from collections import deque

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSET_DIR = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
REFS_DIR = os.path.join(ASSET_DIR, "refs")
OUT = os.path.join(ASSET_DIR, "glyphs_date")

CROP_BOX_ORIGINAL = (170, 2780, 2280, 2960)
TARGET_DIGIT_HEIGHT = 36
BASELINE_TOP = 1
BASELINE_BOTTOM = 36
BASELINE_EDGE_PEAK = 0.72
LINE_H = 38

# 补充票面 03/01 的扫描略软；仅记录来源，不额外改变字形轮廓。
SOURCES = {
    "05": {
        "file": "05_date_line.png",
        "original_name": "05_2018版_第32261326号_抱汁汁_局长_注册日期2019-06-07_43类_带二维码.png",
        "alpha_floor": 0.065,
        "digits": [
            ("0", (417, 75, 442, 120)),
            ("1", (447, 75, 464, 120)),
            ("2", (390, 75, 414, 120)),
            ("6", (578, 75, 602, 120)),
            ("7", (684, 75, 708, 120)),
            ("9", (471, 75, 495, 120)),
        ],
    },
    "09": {
        "file": "09_date_line.png",
        "original_name": "09_电子证2021_第47691131号_宁夏职业技术学院_局长_注册日期2021-03-14_09类.png",
        "crop_box_original": (480, 2780, 1750, 2870),
        # 09票面有灰色水印；低于0.25的残影必须清掉，否则3/4边缘会带乱码。
        "alpha_floor": 0.25,
        "digits": [
            ("4", (347, 30, 375, 75)),
            ("3", (240, 30, 267, 75)),
        ],
    },
    "01": {
        "file": "01_date_line.png",
        "original_name": "01_2018版_第25197387号_土豆撸冰_局长_注册日期2018-06-28_无二维码.png",
        "alpha_floor": 0.14,
        "refine": True,
        "digits": [
            ("8", (469, 70, 496, 140)),
        ],
    },
}

# 每个数字固定的取字来源与出现序号；目标日期 2024/09/07、2034/09/06 需要
# 0/2/3/4/6/7/9；3/4 改用09高清晰参考票日期行字形，避免03扫描模糊。
SELECTION = {
    "0": ("05", 0),
    "1": ("05", 1),
    "2": ("05", 2),
    "6": ("05", 3),
    "7": ("05", 4),
    "9": ("05", 5),
    "4": ("09", 0),
    "3": ("09", 1),
    "8": ("01", 0),
}


def _keep_largest_component(alpha):
    """只保留最大8连通墨迹域，自动丢弃孤立水印/纸纹噪点；数字各笔画本就连通。"""
    mask = alpha > 0.0
    height, width = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    best = []
    for y in range(height):
        for x in range(width):
            if not mask[y, x] or seen[y, x]:
                continue
            queue = deque([(y, x)])
            seen[y, x] = True
            points = []
            while queue:
                yy, xx = queue.popleft()
                points.append((yy, xx))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = yy + dy, xx + dx
                        if 0 <= ny < height and 0 <= nx < width and \
                                mask[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            queue.append((ny, nx))
            if len(points) > len(best):
                best = points
    if not best:
        raise RuntimeError("日期字形连通域为空")
    out = np.zeros_like(alpha)
    ys = [p[0] for p in best]
    xs = [p[1] for p in best]
    out[ys, xs] = alpha[ys, xs]
    return out


def _extract_alpha(gray, box, floor=0.055):
    x0, y0, x1, y1 = box
    cut = gray[y0:y1, x0:x1].astype(np.float32)
    bg = float(np.percentile(cut, 92))
    ink = float(np.percentile(cut, 3))
    alpha = np.clip((bg - cut) / max(1.0, bg - ink), 0.0, 1.0)
    alpha[alpha < floor] = 0.0
    alpha = _keep_largest_component(alpha)
    ys, xs = np.where(alpha > 0.0)
    if not len(xs):
        raise RuntimeError("日期字形框内未检测到墨迹: %r" % (box,))
    sx1, sx2 = int(xs.min()), int(xs.max()) + 1
    sy1, sy2 = int(ys.min()), int(ys.max()) + 1
    return alpha[sy1:sy2, sx1:sx2], (x0 + sx1, y0 + sy1, x0 + sx2, y0 + sy2)


def _normalize_digit_height(alpha, target_height=TARGET_DIGIT_HEIGHT):
    row_strength = alpha.max(axis=1)
    valid = np.where(row_strength >= 0.15)[0]
    if len(valid):
        alpha = alpha[int(valid.min()):int(valid.max()) + 1]
    height, width = alpha.shape
    if height != target_height:
        img = Image.fromarray(np.uint8(np.clip(alpha * 255.0 + 0.5, 0, 255)), "L")
        img = img.resize((int(width), int(target_height)), Image.LANCZOS)
        img = img.filter(ImageFilter.UnsharpMask(radius=0.5, percent=60, threshold=0))
        alpha = np.asarray(img, dtype=np.float32) / 255.0
        alpha[alpha < 0.02] = 0.0
    # 部分数字首/末行只有很弱的抗锯齿峰，叠加打印纹理后会被阈值判成少1px，
    # 造成视觉上上下不齐；只增强已有首末行的峰值，不向字框外扩笔画。
    for row in (0, -1):
        peak = float(alpha[row].max())
        if 0.0 < peak < BASELINE_EDGE_PEAK:
            alpha[row] = np.clip(alpha[row] * (BASELINE_EDGE_PEAK / peak), 0.0, 1.0)
    return alpha


def _refine_scanned_alpha(alpha):
    img = Image.fromarray(np.uint8(np.clip(alpha * 255.0 + 0.5, 0, 255)), "L")
    img = img.filter(ImageFilter.UnsharpMask(radius=0.6, percent=100, threshold=0))
    arr = np.asarray(img, dtype=np.float32) / 255.0
    arr = np.clip((arr - 0.25) / (0.85 - 0.25), 0.0, 1.0)
    arr[arr < 0.02] = 0.0
    return arr


def main():
    os.makedirs(OUT, exist_ok=True)
    for name in os.listdir(OUT):
        if name.endswith(".png") or name in ("metrics.json", "provenance.json"):
            os.remove(os.path.join(OUT, name))

    extracted = {}
    for source_id, source in SOURCES.items():
        path = os.path.join(REFS_DIR, source["file"])
        rgb = np.asarray(Image.open(path).convert("RGB"), dtype=np.float32)
        # 01 是彩色扫描，彩边会让灰度提取出现重影；取三通道最大值作为亮度，
        # 只有三通道都足够暗的像素才算墨迹，可压掉彩边同时保留黑字主体。
        gray = rgb.max(axis=2) if source_id == "01" else \
            (rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114)
        items = []
        for char, box in source["digits"]:
            alpha, tight = _extract_alpha(gray, box, source["alpha_floor"])
            items.append({
                "index": len(items),
                "char": char,
                "box": [int(v) for v in tight],
                "alpha": alpha,
                "source_size": [int(alpha.shape[1]), int(alpha.shape[0])],
            })
        extracted[source_id] = items

    chosen = {}
    for digit, (source_id, idx) in SELECTION.items():
        item = extracted[source_id][idx]
        if item["char"] != digit:
            raise RuntimeError("取字表校验失败：%s[%s][%d] 实际是 %s"
                               % (digit, source_id, idx, item["char"]))
        alpha = item["alpha"]
        if SOURCES[source_id].get("refine"):
            alpha = _refine_scanned_alpha(alpha)
        alpha = _normalize_digit_height(alpha)
        if alpha.shape[0] != TARGET_DIGIT_HEIGHT:
            raise RuntimeError("日期字形 %s 高度归一失败：%r" % (digit, alpha.shape))
        chosen[digit] = {
            "source_id": source_id,
            "source_item": item,
            "alpha": alpha,
        }

    for digit, item in chosen.items():
        alpha = item["alpha"]
        Image.fromarray(np.uint8(np.clip(alpha * 255.0 + 0.5, 0, 255)), "L").save(
            os.path.join(OUT, digit + ".png")
        )

    all_digits = "0123456789"
    missing = [d for d in all_digits if d not in chosen]
    metrics = {
        "line_h": LINE_H,
        "digit_height": TARGET_DIGIT_HEIGHT,
        "baseline_top": BASELINE_TOP,
        "baseline_bottom": BASELINE_BOTTOM,
        "digit_align": "center",
        "files": {d: d + ".png" for d in sorted(chosen)},
        "missing_digits": missing,
        "note": "申长雨2018版纸质版日期行西文衬线数字；05提供0/1/2/6/7/9，09提供清晰的3/4，01提供8；"
                "统一36px高、顶部1/底部36对齐；未用系统字体；当前参考日期行无数字5。",
    }
    with open(os.path.join(OUT, "metrics.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=2)

    source_records = {}
    for source_id, source in SOURCES.items():
        path = os.path.join(REFS_DIR, source["file"])
        crop_box = source.get("crop_box_original", CROP_BOX_ORIGINAL)
        source_records[source_id] = {
            "file": os.path.relpath(path, ROOT).replace("\\", "/"),
            "original_name": source["original_name"],
            "crop_box_original": list(crop_box),
            "source_sha256": hashlib.sha256(open(path, "rb").read()).hexdigest(),
            "alpha_floor": source["alpha_floor"],
            "refined": bool(source.get("refine")),
            "isolated_noise_filter": "8连通域只保留最大数字主体，孤立水印/噪点自动丢弃",
        }
        if source.get("refine"):
            source_records[source_id]["clarity_refinement"] = {
                "unsharp_radius": 0.6,
                "unsharp_percent": 100,
                "levels_black": 0.25,
                "levels_white": 0.85,
                "color_handling": "01彩色扫描取RGB三通道最大值作为墨迹亮度，压掉彩边重影",
            }

    glyph_records = {}
    for digit, item in chosen.items():
        src = item["source_item"]
        crop_box = SOURCES[item["source_id"]].get("crop_box_original", CROP_BOX_ORIGINAL)
        glyph_records[digit] = {
            "source_id": item["source_id"],
            "source_box": src["box"],
            "source_box_original": [src["box"][i] + crop_box[i % 2] for i in range(4)],
            "source_size": src["source_size"],
            "size": [int(item["alpha"].shape[1]), int(item["alpha"].shape[0])],
            "top_in_line": BASELINE_TOP,
            "bottom_in_line": BASELINE_BOTTOM,
            "height_aligned": True,
            "refined": bool(SOURCES[item["source_id"]].get("refine")),
            "file": digit + ".png",
        }

    provenance = {
        "reference_type": "申长雨2018版纸质版日期行数字（年/月/日）；3/4取09高清晰参考票日期行",
        "sources": source_records,
        "glyphs": glyph_records,
        "missing_digits": missing,
        "target_digit_height": TARGET_DIGIT_HEIGHT,
        "baseline_top": BASELINE_TOP,
        "baseline_bottom": BASELINE_BOTTOM,
        "height_normalization": {
            "target_height": TARGET_DIGIT_HEIGHT,
            "weak_row_threshold": 0.15,
            "resample": "LANCZOS",
            "post_sharpen": {"radius": 0.5, "percent": 60},
            "baseline_edge_peak_floor": BASELINE_EDGE_PEAK,
            "note": "清除极弱灰边后归一到36px；首末行抗锯齿峰值低于0.72时只提升已有像素，确保叠加打印纹理后顶部1/底部36仍可见；不向字框外扩笔画。",
        },
        "note": "日期数字从票面日期行提取，未使用系统字体替代；05提供0/1/2/6/7/9，09提供清晰3/4，01提供8；"
                "09提供高清晰西文衬线3/4以替代偏软的03扫描字形；每个字形只保留最大8连通墨迹域，自动丢弃孤立的水印/噪点残影，09另用0.25阈值并收紧首末行抗锯齿峰值；当前参考日期行无数字5，后续遇到含5日期会报错并需补清晰参考。",
    }
    with open(os.path.join(OUT, "provenance.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(provenance, fh, ensure_ascii=False, indent=2)

    print("extracted digits:", " ".join(sorted(chosen)))
    print("missing digits:", ",".join(missing) if missing else "none")
    print("out:", OUT)


if __name__ == "__main__":
    main()
