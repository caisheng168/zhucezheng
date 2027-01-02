# -*- coding: utf-8 -*-
"""从申长雨 2018 版纸质版参考票面提取右上注册号数字位图字形。

主参考：05_2018版_第32261326号（template.jpg），提取 1、2、3、6；
补充参考（同版纸质票面）：04 提供 7，06 提供 4、0，01 提供 5、8、9。
所有字符均来自票面扫描字形，不使用系统字体；遇到缺数字直接报错。
输出到 assets/cert/shenchangyu_2018_paper/glyphs_regno/（PNG+metrics+provenance）。
"""
import hashlib
import json
import os

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSET_DIR = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
OUT = os.path.join(ASSET_DIR, "glyphs_regno")

# 注册号数字字形统一为 42px 高，画布行高 44，顶行 1、底行 42。
TARGET_DIGIT_HEIGHT = 42
BASELINE_TOP = 1
BASELINE_BOTTOM = 42
LINE_H = 44
DIGIT_CELL = 30.5
LINE_TOP = 427
LINE_X = 1829
CENTER_BOX = [1829, 2071]

# 补充票面（01/06）的扫描字比主票面略软，仅对它们做统一锐化/色阶收紧；
# 04 的 7 与主票面同批扫描，清晰度已一致，保持原像素不额外锐化。
REFINE_UNSHARP_RADIUS = 0.7
REFINE_UNSHARP_PERCENT = 100
REFINE_LEVEL_BLACK = 0.25
REFINE_LEVEL_WHITE = 0.85

SOURCES = {
    "05": {
        "path": os.path.join(ASSET_DIR, "template.jpg"),
        "text": "32261326",
        "region": (1795, 420, 2085, 480),
        "threshold": 190,
        "crop_box": None,
        "original_name": "05_2018版_第32261326号_抱汁汁_局长_注册日期2019-06-07_43类_带二维码.png",
        "refine": False,
    },
    "04": {
        "path": os.path.join(ASSET_DIR, "refs", "04_32261327_regno_text.png"),
        "text": "32261327",
        "region": (150, 10, 440, 75),
        "threshold": 190,
        "crop_box": (1650, 420, 2280, 500),
        "original_name": "04_2018版_第32261327号_抱汁汁_局长_注册日期2019-06-07_35类_带二维码.png",
        "refine": False,
    },
    "06": {
        "path": os.path.join(ASSET_DIR, "refs", "06_34630637_regno_text.png"),
        "text": "34630637",
        "region": (150, 5, 430, 80),
        "threshold": 190,
        "crop_box": (1700, 390, 2300, 470),
        "original_name": "06_2018版_第34630637号_麻小野_局长_注册日期2019-06-28_带二维码.png",
        "refine": True,
    },
    "01": {
        "path": os.path.join(ASSET_DIR, "refs", "01_25197387_regno_text.png"),
        "text": "25197387",
        "region": (160, 5, 440, 70),
        "threshold": 190,
        "crop_box": (1650, 420, 2280, 495),
        "original_name": "01_2018版_第25197387号_土豆撸冰_局长_注册日期2018-06-28_无二维码.png",
        "refine": True,
    },
}

# 每个数字固定的取字来源与出现序号；避免临时换来源导致字形风格漂移。
SELECTION = {
    "3": ("05", 0),
    "2": ("05", 1),
    "6": ("05", 3),
    "1": ("05", 4),
    "7": ("04", 7),
    "4": ("06", 1),
    "0": ("06", 4),
    "5": ("01", 1),
    "8": ("01", 6),
    "9": ("01", 3),
}


def _column_runs(mask):
    runs = []
    start = None
    for i, occupied in enumerate(mask):
        if occupied and start is None:
            start = i
        elif not occupied and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(mask)))
    return runs


def _extract_alpha(arr, box):
    x1, y1, x2, y2 = box
    rgb = arr[y1:y2, x1:x2].astype(np.float32)
    gray = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    bg = float(np.percentile(gray, 92))
    ink = float(np.percentile(gray, 3))
    denom = max(1.0, bg - ink)
    alpha = np.clip((bg - gray) / denom, 0.0, 1.0)
    alpha[alpha < 0.045] = 0.0
    ys, xs = np.where(alpha > 0.045)
    if not len(xs):
        raise RuntimeError("注册号字形框内未检测到墨迹: %r" % (box,))
    sx1, sx2 = int(xs.min()), int(xs.max()) + 1
    sy1, sy2 = int(ys.min()), int(ys.max()) + 1
    return alpha[sy1:sy2, sx1:sx2], (x1 + sx1, y1 + sy1, x1 + sx2, y1 + sy2)


def _refine_scanned_alpha(alpha):
    image = Image.fromarray(np.uint8(np.clip(alpha * 255.0 + 0.5, 0, 255)), "L")
    image = image.filter(
        ImageFilter.UnsharpMask(
            radius=REFINE_UNSHARP_RADIUS,
            percent=REFINE_UNSHARP_PERCENT,
            threshold=0,
        )
    )
    arr = np.asarray(image, dtype=np.float32) / 255.0
    arr = np.clip((arr - REFINE_LEVEL_BLACK) / (REFINE_LEVEL_WHITE - REFINE_LEVEL_BLACK), 0.0, 1.0)
    arr[arr < 0.02] = 0.0
    return arr


def _normalize_digit_height(alpha, target_height=TARGET_DIGIT_HEIGHT):
    row_strength = alpha.max(axis=1)
    valid_rows = np.where(row_strength >= 0.15)[0]
    if len(valid_rows):
        alpha = alpha[int(valid_rows.min()):int(valid_rows.max()) + 1]
    height, width = alpha.shape
    if height == target_height:
        return alpha
    image = Image.fromarray(np.uint8(np.clip(alpha * 255.0 + 0.5, 0, 255)), "L")
    image = image.resize((int(width), int(target_height)), Image.LANCZOS)
    image = image.filter(ImageFilter.UnsharpMask(radius=0.5, percent=60, threshold=0))
    arr = np.asarray(image, dtype=np.float32) / 255.0
    arr[arr < 0.02] = 0.0
    return arr


def _source_glyphs(source_id, source):
    im = Image.open(source["path"]).convert("RGB")
    arr = np.array(im)
    gray = arr[..., 0] * 0.299 + arr[..., 1] * 0.587 + arr[..., 2] * 0.114
    x0, y0, x1, y1 = source["region"]
    band = gray[y0:y1, x0:x1]
    runs = _column_runs((band < source["threshold"]).any(axis=0))
    text = source["text"]
    if len(runs) != len(text):
        raise RuntimeError(
            "%s 注册号数字切分数量不一致：期望 %d 个，实际 %d 个（runs=%r）"
            % (source_id, len(text), len(runs), [(x0 + a, x0 + b) for a, b in runs])
        )
    out = []
    for i, ((a, b), ch) in enumerate(zip(runs, text)):
        xa, xb = x0 + a, x0 + b
        rows = np.where((gray[y0:y1, xa:xb] < source["threshold"]).any(axis=1))[0]
        if not len(rows):
            raise RuntimeError("%s 第 %d 位数字 %r 没有行墨迹" % (source_id, i, ch))
        ya, yb = y0 + int(rows.min()), y0 + int(rows.max()) + 1
        alpha, tight = _extract_alpha(arr, (xa, ya, xb, yb))
        out.append(
            {
                "index": i,
                "char": ch,
                "box": tight,
                "alpha": alpha,
                "source_size": (int(alpha.shape[1]), int(alpha.shape[0])),
            }
        )
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    for name in os.listdir(OUT):
        if name.endswith(".png") or name in ("metrics.json", "provenance.json"):
            os.remove(os.path.join(OUT, name))

    extracted = {}
    for source_id, source in SOURCES.items():
        extracted[source_id] = _source_glyphs(source_id, source)

    missing = [d for d in "0123456789" if d not in SELECTION]
    if missing:
        raise RuntimeError("注册号数字字形缺失：%s；请补清晰参考图后重新提取，不使用字体替代" % ",".join(missing))

    chosen = {}
    for digit in "0123456789":
        source_id, idx = SELECTION[digit]
        item = extracted[source_id][idx]
        if item["char"] != digit:
            raise RuntimeError(
                "取字表校验失败：%s 的 %s[%d] 实际是 %s" % (digit, source_id, idx, item["char"])
            )
        alpha = item["alpha"]
        refined = bool(SOURCES[source_id]["refine"])
        if refined:
            alpha = _refine_scanned_alpha(alpha)
        alpha = _normalize_digit_height(alpha)
        if alpha.shape[0] != TARGET_DIGIT_HEIGHT:
            raise RuntimeError("字形 %s 高度归一失败：%r" % (digit, alpha.shape))
        chosen[digit] = {
            "source_id": source_id,
            "source_item": item,
            "alpha": alpha,
            "refined": refined,
        }

    for digit, item in chosen.items():
        alpha = item["alpha"]
        Image.fromarray(np.uint8(np.clip(alpha * 255.0 + 0.5, 0, 255)), "L").save(
            os.path.join(OUT, digit + ".png")
        )

    metrics = {
        "line_h": LINE_H,
        "digit_height": TARGET_DIGIT_HEIGHT,
        "baseline_top": BASELINE_TOP,
        "baseline_bottom": BASELINE_BOTTOM,
        "digit_cell": DIGIT_CELL,
        "digit_align": "center",
        "advances": {d: DIGIT_CELL for d in "0123456789"},
        "tops": {d: BASELINE_TOP for d in "0123456789"},
        "files": {d: d + ".png" for d in "0123456789"},
        "missing_digits": [],
        "note": "申长雨2018版纸质版右上注册号数字；主票面提取1/2/3/6，04补7，06补4/0，01补5/8/9；统一42px高、顶部1/底部42对齐，1px级纵向归一；未用系统字体。",
    }
    with open(os.path.join(OUT, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=2)

    source_records = {}
    for source_id, source in SOURCES.items():
        sha = hashlib.sha256(open(source["path"], "rb").read()).hexdigest()
        rec = {
            "file": os.path.relpath(source["path"], ROOT).replace("\\", "/"),
            "sha256": sha,
            "original_name": source["original_name"],
            "reference_text": source["text"],
            "crop_box_original": list(source["crop_box"]) if source["crop_box"] else None,
            "threshold": source["threshold"],
            "refined": bool(source["refine"]),
        }
        if source["refine"]:
            rec["clarity_refinement"] = {
                "unsharp_radius": REFINE_UNSHARP_RADIUS,
                "unsharp_percent": REFINE_UNSHARP_PERCENT,
                "levels_black": REFINE_LEVEL_BLACK,
                "levels_white": REFINE_LEVEL_WHITE,
                "note": "仅对01/06补充票面数字做扫描锐化与色阶收紧，不改变来源轮廓、不使用字体替换",
            }
        source_records[source_id] = rec

    glyph_records = {}
    for digit in "0123456789":
        item = chosen[digit]
        src = item["source_item"]
        box = src["box"]
        crop = SOURCES[item["source_id"]]["crop_box"]
        original_box = [int(box[0] + crop[0]), int(box[1] + crop[1]), int(box[2] + crop[0]), int(box[3] + crop[1])] if crop else [int(v) for v in box]
        glyph_records[digit] = {
            "source_id": item["source_id"],
            "source_original_name": SOURCES[item["source_id"]]["original_name"],
            "source_box": list(box),
            "source_box_original": original_box,
            "source_size": list(src["source_size"]),
            "size": [int(item["alpha"].shape[1]), int(item["alpha"].shape[0])],
            "top_in_line": BASELINE_TOP,
            "bottom_in_line": BASELINE_BOTTOM,
            "height_aligned": True,
            "refined": item["refined"],
            "file": digit + ".png",
        }

    provenance = {
        "reference_type": "申长雨2018版纸质版右上注册号（第 号之间数字）",
        "sources": source_records,
        "glyphs": glyph_records,
        "line_top": LINE_TOP,
        "line_x": LINE_X,
        "center_box": CENTER_BOX,
        "target_digit_height": TARGET_DIGIT_HEIGHT,
        "baseline_top": BASELINE_TOP,
        "baseline_bottom": BASELINE_BOTTOM,
        "digit_cell": DIGIT_CELL,
        "digit_align": "center",
        "height_normalization": {
            "target_height": TARGET_DIGIT_HEIGHT,
            "weak_row_threshold": 0.15,
            "resample": "LANCZOS",
            "post_sharpen": {"radius": 0.5, "percent": 60},
            "note": "清除顶部/底部极弱灰边后仅做1px级纵向归一到42px，不改变字形来源和字符宽度；保留数字自然宽窄，在30.5px固定字格内居中。",
        },
        "note": "主参考05提供1/2/3/6，04提供7，06提供4/0，01提供5/8/9；所有字形来自2018纸质票面，未使用系统字体替代。第/号原票面字符不做字形替换。",
    }
    with open(os.path.join(OUT, "provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(provenance, fh, ensure_ascii=False, indent=2)

    print("extracted digits:", " ".join(sorted(chosen)))
    print("missing digits:", "none")
    print("out:", OUT)


if __name__ == "__main__":
    main()
