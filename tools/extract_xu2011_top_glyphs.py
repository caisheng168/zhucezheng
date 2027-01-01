# -*- coding: utf-8 -*-
"""从许瑞表 2011 版底图和参考票面提取右上注册号区数字位图字形。

注册号区字体与左上小字不同，单独输出到：
  assets/cert/xu_ruibiao_2011/glyphs_top/
  0-9.png、metrics.json、provenance.json

底图提供 0/2/4/5/6/9；3/7/8 来自 09_8377974 右上注册号，
1 来自 16_10259600 右上注册号。只做字形提取与按原比例缩放，不改原票面。
"""
import hashlib
import json
import os

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "assets", "cert", "xu_ruibiao_2011", "template.png")
OUT = os.path.join(ROOT, "assets", "cert", "xu_ruibiao_2011", "glyphs_top")
REF_DIR = os.path.join(ROOT, "assets", "cert", "xu_ruibiao_2011", "refs_top")

# 底图右上数字的原生坐标框（x1,y1,x2,y2；右/下开区间）
BASE_BOXES = {
    "0": (2478, 380, 2514, 442),
    "2": (2515, 380, 2552, 442),
    "4": (2438, 380, 2476, 442),
    "5": (2631, 380, 2663, 442),
    "6": (2401, 380, 2438, 442),
    "9": (2553, 380, 2589, 442),
}

# 其他页面右上注册号：裁片内局部坐标框
EXTRA = {
    "1": {
        "strip": "top_16_10259600.png",
        "box": (148, 48, 166, 91),
        "original": "16_2013版_第10259600号_局长签发_2013-02-07至2023-02-06.png",
        "size": (1828, 2716),
        "origin": (1220, 110),
        "target_h": 51,
        "post": {"gamma": 1.12, "blur": 0.30, "gain": 0.94},
    },
    "3": {
        "strip": "top_09_8377974.png",
        "box": (232, 38, 259, 82),
        "original": "09_2011版_第8377974号_茶大爷_局长签发_2011-06-21至2021-06-20.png",
        "size": (2481, 3509),
        "origin": (1700, 290),
        "target_h": 51,
        "post": {"gamma": 1.12, "blur": 0.30, "gain": 0.94},
    },
    "7": {
        "strip": "top_09_8377974.png",
        "box": (263, 38, 291, 82),
        "original": "09_2011版_第8377974号_茶大爷_局长签发_2011-06-21至2021-06-20.png",
        "size": (2481, 3509),
        "origin": (1700, 290),
        "target_h": 51,
        "post": {"gamma": 1.12, "blur": 0.30, "gain": 0.94},
    },
    "8": {
        "strip": "top_09_8377974.png",
        "box": (204, 38, 230, 83),
        "original": "09_2011版_第8377974号_茶大爷_局长签发_2011-06-21至2021-06-20.png",
        "size": (2481, 3509),
        "origin": (1700, 290),
        "target_h": 51,
        "post": {"gamma": 1.12, "blur": 0.30, "gain": 0.94},
    },
}


def tight_alpha(a, cut=0.12):
    ys, xs = np.where(a > cut)
    if len(xs) == 0:
        raise RuntimeError("字形区未检测到墨迹")
    return a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def alpha_base(arr, box):
    """底图黄色纸面上的字形，使用与条码字形相同的灰阶覆盖度提取。"""
    x1, y1, x2, y2 = box
    rgb = arr[y1:y2, x1:x2].astype(np.float32)
    gray = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    a = np.clip((205.0 - gray) / (205.0 - 55.0), 0.0, 1.0)
    a[a < 0.06] = 0.0
    return tight_alpha(a)


def resize_mask_to_height(a, target_vis_h=51, thresh=0.48):
    """将字形缩放到可见笔画高度约 51px，保留原比例并紧裁可见行。"""
    a = np.clip(a.astype(np.float32), 0.0, 1.0)
    h, w = a.shape
    target_h = float(target_vis_h)
    b = a
    rows = np.where((a > thresh).any(1))[0]
    for _ in range(8):
        img = Image.fromarray(np.uint8(np.clip(a * 255.0, 0, 255))).resize(
            (max(1, int(round(w * target_h / float(h)))), max(1, int(round(target_h)))),
            Image.LANCZOS,
        )
        b = np.array(img).astype(np.float32) / 255.0
        rows = np.where((b > thresh).any(1))[0]
        if len(rows) == 0:
            raise RuntimeError("缩放后未检测到数字笔画")
        vis_h = int(rows.max() - rows.min() + 1)
        if vis_h == int(target_vis_h):
            break
        target_h *= float(target_vis_h) / float(vis_h)
    b = b[rows.min():rows.max() + 1]
    cols = np.where((b > 0.03).any(0))[0]
    b = b[:, cols.min():cols.max() + 1]
    b[b < 0.03] = 0.0
    return b


def alpha_white(path, box):
    """白纸参考票面：按局部纸色估计覆盖度。"""
    arr = np.array(Image.open(path).convert("RGB"))
    x1, y1, x2, y2 = box
    rgb = arr[y1:y2, x1:x2].astype(np.float32)
    gray = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    bg = float(np.percentile(gray, 95))
    a = np.clip((bg - gray) / (bg - 35.0), 0.0, 1.0)
    a[a < 0.10] = 0.0
    return tight_alpha(a)


def normalized_extra(info):
    a = alpha_white(os.path.join(REF_DIR, info["strip"]), info["box"])
    h, w = a.shape
    target_h = int(info.get("target_h", 51))
    target_w = max(1, int(round(w * target_h / float(h))))
    img = Image.fromarray(np.uint8(np.clip(a * 255.0, 0, 255))).resize(
        (target_w, target_h), Image.LANCZOS
    )
    z = np.array(img).astype(np.float32) / 255.0
    post = info.get("post") or {}
    gamma = float(post.get("gamma", 1.0))
    if gamma != 1.0:
        z = np.power(np.clip(z, 0.0, 1.0), gamma)
    blur = float(post.get("blur", 0.0))
    if blur > 0:
        z = np.array(
            Image.fromarray(np.uint8(np.clip(z * 255.0, 0, 255))).filter(
                ImageFilter.GaussianBlur(blur)
            )
        ).astype(np.float32) / 255.0
    gain = float(post.get("gain", 1.0))
    if gain != 1.0:
        z = np.clip(z * gain, 0.0, 1.0)
    z[z < 0.03] = 0.0
    ys, xs = np.where(z > 0.05)
    z = z[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    z = resize_mask_to_height(z, 51)
    return z, {"source_w": w, "source_h": h, "target_w": int(z.shape[1]),
               "target_h": int(z.shape[0]), "post": post}


def save_mask(name, a):
    out = (np.clip(a, 0, 1) * 255.0 + 0.5).astype(np.uint8)
    Image.fromarray(out, "L").save(os.path.join(OUT, name + ".png"))


def main():
    os.makedirs(OUT, exist_ok=True)
    arr = np.array(Image.open(SRC).convert("RGB"))
    alphas = {}
    base_meta = {}
    for ch, box in BASE_BOXES.items():
        raw = alpha_base(arr, box)
        alphas[ch] = resize_mask_to_height(raw, 51)
        base_meta[ch] = {"box": list(box), "raw_size": [int(raw.shape[1]), int(raw.shape[0])],
                         "size": [int(alphas[ch].shape[1]), int(alphas[ch].shape[0])]}
    extra_meta = {}
    for ch, info in EXTRA.items():
        g, meta = normalized_extra(info)
        alphas[ch] = g
        extra_meta[ch] = meta

    for ch, a in alphas.items():
        save_mask(ch, a)

    missing = [d for d in "0123456789" if d not in alphas]
    # 右上数字字格：底图数字中心平均步进约38.0px（字号51px），
    # 目标473... 与本区相同高度；数字在固定字格内居中。
    adv = {d: 38.0 for d in "0123456789"}
    tops = {d: 51 - int(alphas[d].shape[0]) for d in "0123456789"}
    files = {d: d + ".png" for d in "0123456789"}
    metrics = {
        "line_h": 52,
        "advances": adv,
        "tops": tops,
        "files": files,
        "missing_digits": missing,
        "digit_cell": 38.0,
        "note": "许瑞表2011版右上注册号区；底图提取0/2/4/5/6/9，3/7/8取自09_8377974右上，1取自16_10259600右上，数字单独提取，不用左上小字字形",
    }
    with open(os.path.join(OUT, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=2)

    extra_prov = {}
    for ch, info in EXTRA.items():
        strip_path = os.path.join(REF_DIR, info["strip"])
        with open(strip_path, "rb") as fh:
            strip_sha = hashlib.sha256(fh.read()).hexdigest()
        extra_prov[ch] = {
            "strip": os.path.relpath(strip_path, ROOT).replace("\\", "/"),
            "strip_sha256": strip_sha,
            "original_file": info["original"],
            "original_size": list(info["size"]),
            "origin_in_original": list(info["origin"]),
            "box_in_strip": list(info["box"]),
            "target_size": [int(alphas[ch].shape[1]), int(alphas[ch].shape[0])],
            "target_height": extra_meta[ch]["target_h"],
            "post": extra_meta[ch].get("post", {}),
            "source_glyph_size": [extra_meta[ch]["source_w"], extra_meta[ch]["source_h"]],
        }
    prov = {
        "source": SRC,
        "source_size": [arr.shape[1], arr.shape[0]],
        "base_glyphs": base_meta,
        "extra_sources": extra_prov,
        "missing_digits": missing,
        "digit_cell": 38.0,
    }
    with open(os.path.join(OUT, "provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(prov, fh, ensure_ascii=False, indent=2)
    print("glyphs:", ", ".join(sorted(alphas)))
    print("missing digits:", ", ".join(missing) if missing else "none")
    for ch in sorted(alphas):
        a = alphas[ch]
        print(" ", ch, a.shape, "tops", tops[ch], "mass", round(float(a.sum()), 1))
    print("out:", OUT)


if __name__ == "__main__":
    main()
