# -*- coding: utf-8 -*-
"""从申长雨 2018 版纸质版参考底图提取左上编码文字位图字形。

只使用底图里实际出现的字符；不生成、不借用系统字体补齐未出现的数字/字母。
本张参考图的编码文字为 ``*TMZC32261326D01T190705*``，缺少数字 4、8；
补充参考图 `06_2018版_第34630637号_麻小野_局长_注册日期2019-06-28_带二维码.png`
的编码文字为 ``*TMZC34630637D01T190802*``，只从其中补充提取 4、8 的位图字形，
仍不使用系统字体。主参考图优先，补充图只填补主参考图缺失的字符。

输出到 ``assets/cert/shenchangyu_2018_paper/glyphs_code/``：
  PNG（白=墨迹覆盖度）、metrics.json、provenance.json
"""
import hashlib
import json
import os

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSET_DIR = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
SRC = os.path.join(ASSET_DIR, "template.jpg")
OUT = os.path.join(ASSET_DIR, "glyphs_code")
REF_TEXT = "*TMZC32261326D01T190705*"
REF_SOURCE_NAME = "05_2018版_第32261326号_抱汁汁_局长_注册日期2019-06-07_43类_带二维码.png"

# 补充参考图（仅用于缺少的 4、8）编码文字区域已裁切为局部 PNG。
SUPP_SRC = os.path.join(ASSET_DIR, "refs", "06_34630637_code_text.png")
SUPP_REF_TEXT = "*TMZC34630637D01T190802*"
SUPP_SOURCE_NAME = "06_2018版_第34630637号_麻小野_局长_注册日期2019-06-28_带二维码.png"
SUPP_CROP_ORIGINAL_BOX = (300, 460, 850, 510)
SUPP_LINE_Y0, SUPP_LINE_Y1 = 8, 42
SUPP_LINE_TOP = 11  # 原图文字行顶部 471 相对裁切顶部 460 的偏移
# 票面扫描存在轻微倾斜，原字形顶部/底部并不完全齐平；输出把所有字母和
# 数字统一到 25px 高，并将墨迹顶行对齐到 1、底行对齐到 25（0 基），
# 同时保证上下两条对齐线；星号保留参考票面位置，不参与对齐。
TARGET_GLYPH_HEIGHT = 25
BASELINE_TOP = 1
BASELINE_BOTTOM = 25
# 06 参考图的编码文字比主参考图略软；4、8 仅做扫描锐化与色阶收紧，
# 用来匹配主参考图数字的边缘锐度、中间灰占比和墨量，不改变来源字形。
SUPP_SHARPEN_RADIUS = 0.7
SUPP_SHARPEN_PERCENT = 100
SUPP_LEVEL_BLACK = 0.25
SUPP_LEVEL_WHITE = 0.85

# 编码文字在原图中的行范围与列切分阈值。
LINE_Y0, LINE_Y1 = 480, 520
LINE_X0, LINE_X1 = 280, 810
COL_THRESHOLD = 170
INK_THRESHOLD_FOR_ROW = 190
LINE_TOP = 486

# 字符步进按参考票面实测的起点差标定；数字使用固定字格，接近原票面节奏。
ADVANCES = {
    "*": 13.0,
    "T": 24.8,
    "M": 28.0,
    "Z": 20.0,
    "C": 24.0,
    "D": 25.2,
}
DIGIT_CELL = 20.6
# 参考图中的数字墨迹从字格左侧开始，窄数字（1）右侧留白；
# render_glyph_line 默认把数字居中到字格，这里显式记录为 left。
DIGIT_ALIGN = "left"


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
    # 去掉纸面微灰底色；保留抗锯齿边缘。
    alpha[alpha < 0.045] = 0.0
    ys, xs = np.where(alpha > 0.045)
    if len(xs) == 0:
        raise RuntimeError("字形框内未检测到墨迹: %r" % (box,))
    sx1, sx2 = int(xs.min()), int(xs.max()) + 1
    sy1, sy2 = int(ys.min()), int(ys.max()) + 1
    return alpha[sy1:sy2, sx1:sx2], (x1 + sx1, y1 + sy1, x1 + sx2, y1 + sy2)


def _refine_supplemental_alpha(alpha):
    """收紧补充票面字形的灰边，使 4/8 的边缘锐度和墨量与主票面数字一致。"""
    image = Image.fromarray(np.uint8(np.clip(alpha * 255.0 + 0.5, 0, 255)), "L")
    image = image.filter(
        ImageFilter.UnsharpMask(
            radius=SUPP_SHARPEN_RADIUS,
            percent=SUPP_SHARPEN_PERCENT,
            threshold=0,
        )
    )
    arr = np.asarray(image, dtype=np.float32) / 255.0
    arr = np.clip((arr - SUPP_LEVEL_BLACK) / (SUPP_LEVEL_WHITE - SUPP_LEVEL_BLACK), 0.0, 1.0)
    arr[arr < 0.02] = 0.0
    return arr


def _normalize_glyph_height(alpha, target_height=TARGET_GLYPH_HEIGHT):
    """只做 1px 级别的纵向高度归一，保证字母和数字上下边同时对齐。"""
    # 去掉锐化后仅剩的极弱灰边行，否则 8 顶部会留下 1px 视觉空档。
    row_strength = alpha.max(axis=1)
    valid_rows = np.where(row_strength >= 0.15)[0]
    if len(valid_rows):
        alpha = alpha[int(valid_rows.min()):int(valid_rows.max()) + 1]
    height, width = alpha.shape
    if height == target_height:
        return alpha
    image = Image.fromarray(np.uint8(np.clip(alpha * 255.0 + 0.5, 0, 255)), "L")
    image = image.resize((int(width), int(target_height)), Image.LANCZOS)
    # 抵消 1px 纵向重采样带来的轻微软化，保持与未重采样字形一致的锐度。
    image = image.filter(ImageFilter.UnsharpMask(radius=0.5, percent=60, threshold=0))
    arr = np.asarray(image, dtype=np.float32) / 255.0
    arr[arr < 0.02] = 0.0
    return arr


def main():
    os.makedirs(OUT, exist_ok=True)
    # 清掉旧字形，避免上次遗留的 4/8 被误用。
    for name in os.listdir(OUT):
        if name.endswith(".png") or name in ("metrics.json", "provenance.json"):
            os.remove(os.path.join(OUT, name))

    im = Image.open(SRC).convert("RGB")
    arr = np.array(im)
    gray = arr[..., 0] * 0.299 + arr[..., 1] * 0.587 + arr[..., 2] * 0.114
    band = gray[LINE_Y0:LINE_Y1, LINE_X0:LINE_X1]
    col_mask = (band < COL_THRESHOLD).any(axis=0)
    runs = _column_runs(col_mask)
    if len(runs) != len(REF_TEXT):
        raise RuntimeError(
            "编码文字切分数量不一致：期望 %d 个字符，实际 %d 个（boxes=%r）"
            % (len(REF_TEXT), len(runs), [(a + LINE_X0, b + LINE_X0) for a, b in runs])
        )

    occurrences = {}
    proposed = []
    for i, ((a, b), ch) in enumerate(zip(runs, REF_TEXT)):
        x1, x2 = a + LINE_X0, b + LINE_X0
        rows = np.where((gray[LINE_Y0:LINE_Y1, x1:x2] < INK_THRESHOLD_FOR_ROW).any(axis=1))[0]
        if not len(rows):
            raise RuntimeError("字符 %r 第 %d 位没有行墨迹" % (ch, i))
        y1, y2 = LINE_Y0 + int(rows.min()), LINE_Y0 + int(rows.max()) + 1
        alpha, tight_box = _extract_alpha(arr, (x1, y1, x2, y2))
        occurrences.setdefault(ch, []).append((i, tight_box, alpha))

    # 每个字符只取一次出现处，保留扫描原字形；多出现时取墨迹面积较大且不靠边的。
    chosen = {}
    for ch, items in occurrences.items():
        # 选择最靠近中间的首次出现，避免边缘裁切和压缩噪声影响。
        idx, box, alpha = items[0]
        if len(items) > 1:
            # 统一按原 bbox 高度，优先取高度适中且面积大的出现。
            heights = [it[2].shape[0] for it in items]
            max_h = max(heights)
            for it in items:
                if it[2].shape[0] == max_h:
                    idx, box, alpha = it
                    break
        chosen[ch] = (idx, box, alpha)
        proposed.append((ch, idx, box, alpha.shape[::-1]))

    # 主参考图缺少 4、8，从补充参考图中提取；仅补缺，不覆盖主参考图已有字形。
    supp_chosen = {}
    supp_im = Image.open(SUPP_SRC).convert("RGB")
    supp_arr = np.array(supp_im)
    sg = supp_arr[..., 0] * 0.299 + supp_arr[..., 1] * 0.587 + supp_arr[..., 2] * 0.114
    supp_band = sg[SUPP_LINE_Y0:SUPP_LINE_Y1, :]
    supp_mask = (supp_band < COL_THRESHOLD).any(axis=0)
    supp_runs = _column_runs(supp_mask)
    if len(supp_runs) != len(SUPP_REF_TEXT):
        raise RuntimeError(
            "补充编码文字切分数量不一致：期望 %d 个字符，实际 %d 个（boxes=%r）"
            % (len(SUPP_REF_TEXT), len(supp_runs), supp_runs)
        )
    for i, ((a, b), ch) in enumerate(zip(supp_runs, SUPP_REF_TEXT)):
        if ch not in ("4", "8") or ch in chosen or ch in supp_chosen:
            continue
        cols = np.where((sg[SUPP_LINE_Y0:SUPP_LINE_Y1, a:b] < INK_THRESHOLD_FOR_ROW).any(axis=1))[0]
        if not len(cols):
            raise RuntimeError("补充字符 %r 第 %d 位没有行墨迹" % (ch, i))
        y1, y2 = SUPP_LINE_Y0 + int(cols.min()), SUPP_LINE_Y0 + int(cols.max()) + 1
        alpha, tight_box = _extract_alpha(supp_arr, (a, y1, b, y2))
        alpha = _refine_supplemental_alpha(alpha)
        supp_chosen[ch] = (i, tight_box, alpha)
    for ch, (idx, box, alpha) in supp_chosen.items():
        chosen[ch] = (idx, box, alpha)
        proposed.append((ch, idx, box, alpha.shape[::-1]))

    # 记录原始提取尺寸；字母和数字随后归一为统一高度，星号保持原样。
    source_sizes = {
        ch: (int(alpha.shape[1]), int(alpha.shape[0]))
        for ch, (idx, box, alpha) in chosen.items()
    }
    for ch, (idx, box, alpha) in list(chosen.items()):
        if ch.isalnum():
            chosen[ch] = (idx, box, _normalize_glyph_height(alpha))

    for ch, (idx, box, alpha) in chosen.items():
        fname = "star.png" if ch == "*" else ch + ".png"
        Image.fromarray(np.uint8(np.clip(alpha * 255.0 + 0.5, 0, 255)), "L").save(
            os.path.join(OUT, fname)
        )

    advances = dict(ADVANCES)
    tops = {}
    files = {}
    for ch, (idx, box, alpha) in chosen.items():
        if ch.isdigit():
            advances[ch] = DIGIT_CELL
        files[ch] = "star.png" if ch == "*" else ch + ".png"
        if ch.isalnum():
            # 字母和数字统一高度后，同时锁定顶行1、底行25。
            tops[ch] = BASELINE_BOTTOM + 1 - int(alpha.shape[0])
            if tops[ch] != BASELINE_TOP:
                raise RuntimeError(
                    "字母数字高度归一失败：%r 高度=%d，预期顶行=%d"
                    % (ch, int(alpha.shape[0]), BASELINE_TOP)
                )
        else:
            tops[ch] = int(box[1] - LINE_TOP)

    missing_digits = [d for d in "0123456789" if d not in chosen]
    metrics = {
        "line_h": 27,
        "letter_digit_height": TARGET_GLYPH_HEIGHT,
        "baseline_top": BASELINE_TOP,
        "baseline_bottom": BASELINE_BOTTOM,
        "advances": advances,
        "tops": tops,
        "files": files,
        "digit_cell": DIGIT_CELL,
        "digit_align": DIGIT_ALIGN,
        "kern": {"1T": -2.0},
        "missing_digits": missing_digits,
        "missing_digits_note": "主参考图缺 4、8，已从 06 参考票面 glyphs_code 提取并补入；仍遇到未出现字符会报错，不用字体替代。",
        "note": "申长雨2018版纸质版左上编码文字；字符均从参考票面提取，4、8 来自补充票面 34630637；字母和数字统一25px高，顶行1/底行25对齐，星号保留原票面位置。",
    }
    with open(os.path.join(OUT, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=2)

    src_sha = hashlib.sha256(open(SRC, "rb").read()).hexdigest()
    supp_sha = hashlib.sha256(open(SUPP_SRC, "rb").read()).hexdigest()
    provenance = {
        "source": "assets/cert/shenchangyu_2018_paper/template.jpg",
        "source_sha256": src_sha,
        "source_original_name": REF_SOURCE_NAME,
        "source_size": [im.width, im.height],
        "reference_text": REF_TEXT,
        "reference_text_bbox": [295, 486, 793, 513],
        "line_top": LINE_TOP,
        "letter_digit_height": TARGET_GLYPH_HEIGHT,
        "baseline_top": BASELINE_TOP,
        "baseline_bottom": BASELINE_BOTTOM,
        "alignment_note": "字母与数字统一为25px高，墨迹顶行对齐到1、底行对齐到25；星号保留参考票面位置，不参与上下对齐。",
        "height_normalization": {
            "target_height": TARGET_GLYPH_HEIGHT,
            "weak_row_threshold": 0.15,
            "resample": "LANCZOS",
            "post_sharpen": {"radius": 0.5, "percent": 60},
            "note": "清除顶部/底部极弱灰边后纵向归一到25px；仅1px级别调整，不改变字体来源和字符宽度",
        },
        "glyphs": {
            ch: {
                "occurrence_index": idx,
                "source": "supplemental_06" if ch in supp_chosen else "template.jpg",
                "source_box": list(box),
                "source_size": list(source_sizes[ch]),
                "size": [int(alpha.shape[1]), int(alpha.shape[0])],
                "height_aligned": bool(ch.isalnum()),
                "top_in_line": tops[ch],
                "bottom_in_line": tops[ch] + int(alpha.shape[0]) - 1,
                "file": "star.png" if ch == "*" else ch + ".png",
            }
            for ch, (idx, box, alpha) in sorted(chosen.items())
        },
        "supplemental_sources": {
            "crop_file": os.path.relpath(SUPP_SRC, ROOT).replace("\\", "/"),
            "crop_sha256": supp_sha,
            "source_original_name": SUPP_SOURCE_NAME,
            "crop_original_box": list(SUPP_CROP_ORIGINAL_BOX),
            "reference_text": SUPP_REF_TEXT,
            "reference_text_bbox_original": [343, 471, 838, 496],
            "line_top_original": 471,
            "clarity_refinement": {
                "unsharp_radius": SUPP_SHARPEN_RADIUS,
                "unsharp_percent": SUPP_SHARPEN_PERCENT,
                "levels_black": SUPP_LEVEL_BLACK,
                "levels_white": SUPP_LEVEL_WHITE,
                "note": "仅对补充票面 4、8 做扫描锐化与色阶收紧，不改变来源轮廓，不使用字体替换",
            },
            "glyphs": {
                ch: {
                    "occurrence_index": idx,
                    "source_box_crop": list(box),
                    "source_box_original": [
                        int(box[0] + SUPP_CROP_ORIGINAL_BOX[0]),
                        int(box[1] + SUPP_CROP_ORIGINAL_BOX[1]),
                        int(box[2] + SUPP_CROP_ORIGINAL_BOX[0]),
                        int(box[3] + SUPP_CROP_ORIGINAL_BOX[1]),
                    ],
                    "source_size": [int(alpha.shape[1]), int(alpha.shape[0])],
                    "size": [int(chosen[ch][2].shape[1]), int(chosen[ch][2].shape[0])],
                    "normalized_top": BASELINE_TOP,
                    "normalized_bottom": BASELINE_BOTTOM,
                    "top_in_line": tops[ch],
                }
                for ch, (idx, box, alpha) in sorted(supp_chosen.items())
            },
        },
        "missing_digits": missing_digits,
        "note": "仅取实际出现的字符；4、8 来自 06_34630637 参考票面，其余字符来自主参考票面，未用字体替代。",
    }
    with open(os.path.join(OUT, "provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(provenance, fh, ensure_ascii=False, indent=2)

    print("reference text:", REF_TEXT)
    print("extracted glyphs:", " ".join(sorted(chosen)))
    print("missing digits:", "".join(missing_digits) or "none")
    print("out:", OUT)


if __name__ == "__main__":
    main()
