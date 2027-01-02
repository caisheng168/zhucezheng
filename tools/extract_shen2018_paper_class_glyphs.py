# -*- coding: utf-8 -*-
"""从申长雨 2018 版纸质版票面提取区域6（商品/服务项目标题）的分类数字字形。

主底图标题 ``核定使用商品/服务项目（国际分类：43）`` 提供数字 3、4；
补充参考 04_2018版_第32261327号（标题为 35 类）的局部裁片
``refs/04_32261327_class_title.png`` 提供数字 5。
不生成、不借用系统字体补齐未出现的数字；缺字时替换脚本会直接报错。
输出 ``glyphs_class/``：PNG（白=墨迹覆盖度）、metrics.json、provenance.json。
本脚本是纸质版专用样张管线的字形准备步骤，不是通用自动模板。
"""
import hashlib
import json
import os

import numpy as np
from PIL import Image, ImageFilter

from extract_shen2018_paper_code_glyphs import _extract_alpha

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSET_DIR = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
BASE_SRC = os.path.join(ASSET_DIR, "template.jpg")
SUPP_SRC = os.path.join(ASSET_DIR, "refs", "04_32261327_class_title.png")
OUT = os.path.join(ASSET_DIR, "glyphs_class")
SUPP_CROP_BOX = (1180, 1780, 1360, 1880)

# 主底图标题数字（43）的紧贴墨迹框，原图坐标。
BASE_SOURCES = {
    "4": (1246, 1793, 1275, 1837),
    "3": (1277, 1793, 1304, 1836),
}
# 补充裁片内（相对裁片）数字 5 的紧贴墨迹框；补充票面标题为 35 类。
SUPP_SOURCES = {
    "5": (100, 24, 127, 67),
}
TARGET_GLYPH_HEIGHT = 43
BASELINE_TOP = 0


def _normalize_height(alpha, target=TARGET_GLYPH_HEIGHT):
    """只做 1px 级高度归一，保留来源字形与宽度比例。"""
    height, width = alpha.shape
    if height == target:
        return alpha
    image = Image.fromarray(np.uint8(np.clip(alpha * 255.0 + 0.5, 0, 255)), "L")
    image = image.resize((width, target), Image.LANCZOS)
    image = image.filter(ImageFilter.UnsharpMask(radius=0.5, percent=50, threshold=0))
    return np.asarray(image, dtype=np.float32) / 255.0


def _sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def main():
    os.makedirs(OUT, exist_ok=True)
    base = np.array(Image.open(BASE_SRC).convert("RGB"))
    supp = np.array(Image.open(SUPP_SRC).convert("RGB"))

    glyphs = {}
    provenance_glyphs = {}
    for digit, box in BASE_SOURCES.items():
        glyphs[digit] = _extract_alpha(base, box)
        provenance_glyphs[digit] = {
            "source": os.path.relpath(BASE_SRC, ROOT).replace("\\", "/"),
            "source_box": list(box),
        }
    for digit, box in SUPP_SOURCES.items():
        glyphs[digit] = _extract_alpha(supp, box)
        sx1, sy1, sx2, sy2 = box
        ox1, oy1 = SUPP_CROP_BOX[0], SUPP_CROP_BOX[1]
        provenance_glyphs[digit] = {
            "source": os.path.relpath(SUPP_SRC, ROOT).replace("\\", "/"),
            "source_box": [sx1 + ox1, sy1 + oy1, sx2 + ox1, sy2 + oy1],
            "source_box_in_crop": list(box),
            "original_ref": "04_2018版_第32261327号_抱汁汁_局长_注册日期2019-06-07_35类_带二维码.png",
            "original_crop_box": list(SUPP_CROP_BOX),
        }

    for digit in sorted(glyphs):
        alpha, tight = glyphs[digit]
        src_h, src_w = alpha.shape
        normalized = _normalize_height(alpha)
        img = Image.fromarray(np.uint8(np.clip(normalized, 0, 1) * 255.0 + 0.5), "L")
        img.save(os.path.join(OUT, digit + ".png"))
        provenance_glyphs[digit].update({
            "tight_box": list(tight),
            "source_size": [src_w, src_h],
            "final_size": [int(normalized.shape[1]), int(normalized.shape[0])],
            "height_aligned": True,
            "top_in_line": BASELINE_TOP,
            "bottom_in_line": BASELINE_TOP + TARGET_GLYPH_HEIGHT - 1,
            "alpha_mean": round(float(normalized.mean()), 4),
        })
        print("glyph", digit, "source", (src_w, src_h),
              "final", (normalized.shape[1], normalized.shape[0]))

    metrics = {
        "line": "核定使用商品/服务项目（国际分类：43）",
        "target_height": TARGET_GLYPH_HEIGHT,
        "baseline_top": BASELINE_TOP,
        "available_digits": sorted(glyphs),
        "missing_digits": [str(i) for i in range(10) if str(i) not in glyphs],
        "note": "标题数字为位图字形，保留来源轮廓与扫描灰度；主图提供3/4，补充04票面提供5。",
    }
    with open(os.path.join(OUT, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=2)
    provenance = {
        "base_source": os.path.relpath(BASE_SRC, ROOT).replace("\\", "/"),
        "base_sha256": _sha256(BASE_SRC),
        "supplemental_source": os.path.relpath(SUPP_SRC, ROOT).replace("\\", "/"),
        "supplemental_sha256": _sha256(SUPP_SRC),
        "supplemental_original_crop_box": list(SUPP_CROP_BOX),
        "supplemental_original_ref": "04_2018版_第32261327号_抱汁汁_局长_注册日期2019-06-07_35类_带二维码.png",
        "glyphs": provenance_glyphs,
        "height_normalization": {
            "target_height": TARGET_GLYPH_HEIGHT,
            "baseline_top": BASELINE_TOP,
            "resample": "LANCZOS",
            "post_sharpen": {"radius": 0.5, "percent": 50},
            "note": "仅1px级纵向高度归一；不改来源字体与宽度比例。",
        },
        "note": "全部来自2018版纸质票面标题；不使用系统字体。",
    }
    with open(os.path.join(OUT, "provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(provenance, fh, ensure_ascii=False, indent=2)
    print("extracted digits:", " ".join(sorted(glyphs)))
    print("missing digits: none" if not metrics["missing_digits"] else
          "missing digits: " + " ".join(metrics["missing_digits"]))


if __name__ == "__main__":
    main()
