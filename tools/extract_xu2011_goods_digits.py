# -*- coding: utf-8 -*-
"""提取“核定使用商品（第X类）”标题用的位图数字。

参考源：09_2011版_第8377974号_茶大爷...高清整页，其标题为
“核定使用商品(第 32 类)”，字号和 2011 版底版一致，直接取其标题里的 3。
缺少目标数字时不伪造，由调用方渲染前报错，等待补清晰参考图。
"""
import json
import os

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE_DIR = r"E:\BaiduSyncdisk\新建文件夹\商标注册证签发局长\许瑞表商标注册证\高清整页"
SOURCE = os.path.join(
    SOURCE_DIR,
    "09_2011版_第8377974号_茶大爷_局长签发_2011-06-21至2021-06-20.png",
)
OUT_DIR = os.path.join(ROOT, "assets", "cert", "xu_ruibiao_2011", "glyphs_goods")

# 原票面标题“第 32 类”中的数字 3，裁框含少量纸面余量。
SOURCE_BOX = (665, 1812, 702, 1875)
TARGET_SIZE = (36, 59)
BLUR = 0.22
GAMMA = 1.0

# 同一行标题“核定使用商品(第 32 类)”的整行中文/括号字形，用作标题底版。
TITLE_SOURCE_BOX = (160, 1805, 850, 1890)
TITLE_TARGET_SIZE = (856, 85)
# 缩放后的标题底版中清掉原数字 32 的矩形（相对标题掩码的 x1,x2）。
TITLE_DIGIT_CLEAR_X = (625, 740)


def alpha_of(img, box):
    crop = img.crop(box).convert("RGB")
    gray = np.asarray(crop, dtype=np.float32).mean(axis=2)
    bg = float(np.percentile(gray, 90))
    ink = float(np.percentile(gray, 1))
    alpha = np.clip((bg - gray) / max(1.0, bg - ink), 0.0, 1.0)
    alpha[alpha < 0.10] = 0.0
    ys, xs = np.where(alpha > 0.16)
    if len(xs) == 0:
        raise RuntimeError("参考源中未找到数字字形：%s" % (box,))
    return alpha[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    src = Image.open(SOURCE).convert("RGB")
    alpha = alpha_of(src, SOURCE_BOX)
    mask = Image.fromarray(
        np.clip(alpha * 255.0, 0, 255).astype(np.uint8), "L"
    )
    mask = mask.resize(TARGET_SIZE, Image.LANCZOS)
    if BLUR > 0:
        mask = mask.filter(ImageFilter.GaussianBlur(BLUR))
    arr = np.power(np.asarray(mask, dtype=np.float32) / 255.0, GAMMA)
    mask = Image.fromarray(np.clip(arr * 255.0, 0, 255).astype(np.uint8), "L")
    mask.save(os.path.join(OUT_DIR, "3.png"))

    # 整行中文/括号底版：沿用同一高清标题的字形，避免宋体逐字宽高/括号高度不一致。
    title_alpha = alpha_of(src, TITLE_SOURCE_BOX)
    title_mask = Image.fromarray(
        np.clip(title_alpha * 255.0, 0, 255).astype(np.uint8), "L"
    ).resize(TITLE_TARGET_SIZE, Image.LANCZOS)
    title_arr = np.array(title_mask)
    cx1, cx2 = TITLE_DIGIT_CLEAR_X
    title_arr[:, cx1:cx2] = 0
    Image.fromarray(title_arr, "L").save(os.path.join(OUT_DIR, "title_base.png"))

    provenance = {
        "source": SOURCE,
        "source_box": list(SOURCE_BOX),
        "source_desc": "09_2011版_第8377974号_茶大爷 标题“核定使用商品(第 32 类)”数字3",
        "target_size": list(TARGET_SIZE),
        "digits": {"3": "3.png"},
        "title_base": "title_base.png",
        "title_source_box": list(TITLE_SOURCE_BOX),
        "title_target_size": list(TITLE_TARGET_SIZE),
        "title_digit_clear_x": list(TITLE_DIGIT_CLEAR_X),
        "missing": [],
        "note": "标题里缺其他数字时由 replace_xu2011_goods.py 直接报错，不用替代字体。",
    }
    with open(os.path.join(OUT_DIR, "provenance.json"), "w", encoding="utf-8") as f:
        json.dump(provenance, f, ensure_ascii=False, indent=2)
    print("saved:", os.path.join(OUT_DIR, "3.png"), TARGET_SIZE)
    print("saved:", os.path.join(OUT_DIR, "title_base.png"), TITLE_TARGET_SIZE)


if __name__ == "__main__":
    main()
