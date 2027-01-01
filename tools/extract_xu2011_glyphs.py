# -*- coding: utf-8 -*-
"""从许瑞表 2011 版底图提取左上小字位图字形。

只提取底图上清晰可见的字符，不生成/替代未出现的数字。
输出到 assets/cert/xu_ruibiao_2011/glyphs_code/：
  字形 PNG（白色=墨迹覆盖度）、metrics.json、provenance.json
"""
import hashlib
import json
import os

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "assets", "cert", "xu_ruibiao_2011", "template.png")
OUT = os.path.join(ROOT, "assets", "cert", "xu_ruibiao_2011", "glyphs_code")
REF_DIR = os.path.join(ROOT, "assets", "cert", "xu_ruibiao_2011", "refs")

# 底图缺少的数字，改为从其他页面中更清楚的位置提取（不使用旧位置）。
# box 是裁片内坐标（x1,y1,x2,y2，右/下开区间），避开上方条码和相邻字符。
# 1 来自 11552855（用户提供的新参考）；3/7/8 来自 09_8377974（2011 版高清页）。
EXTRA = {
    "1": {
        "strip": "xu2011_11552855_text.png",
        "box": (101, 12, 115, 56),
        "origin": (400, 276),
        "original": "许瑞表_2014版_第11552855号_妈咪全知道_01.png",
        "size": (1231, 438),
        "target_h": 34,
        "threshold": 0.0,
        "post": {"gamma": 1.2, "blur": 0.35, "gain": 0.90},
    },
    "3": {
        "strip": "xu2011_8377974_text.png",
        "box": (76, 10, 90, 40),
        "origin": (400, 395),
        "original": "09_2011版_第8377974号_茶大爷_局长签发_2011-06-21至2021-06-20.png",
        "size": (2481, 3509),
        "target_h": 34,
        "threshold": 0.0,
        "post": {"gamma": 1.2, "blur": 0.30, "gain": 0.92},
    },
    "7": {
        "strip": "xu2011_8377974_text.png",
        "box": (108, 10, 123, 40),
        "origin": (400, 395),
        "original": "09_2011版_第8377974号_茶大爷_局长签发_2011-06-21至2021-06-20.png",
        "size": (2481, 3509),
        "target_h": 34,
        "threshold": 0.0,
        "post": {"gamma": 1.2, "blur": 0.30, "gain": 0.92},
    },
    "8": {
        "strip": "xu2011_8377974_text.png",
        "box": (58, 10, 74, 40),
        "origin": (400, 395),
        "original": "09_2011版_第8377974号_茶大爷_局长签发_2011-06-21至2021-06-20.png",
        "size": (2481, 3509),
        "target_h": 34,
        "threshold": 0.0,
        "post": {"gamma": 1.2, "blur": 0.30, "gain": 0.92},
    },
}


def alpha_from_box(arr, box, bg=205.0, ink=55.0, cut=0.06):
    x1, y1, x2, y2 = box
    rgb = arr[y1:y2, x1:x2].astype(np.float32)
    gray = rgb[..., 0] * .299 + rgb[..., 1] * .587 + rgb[..., 2] * .114
    a = np.clip((bg - gray) / (bg - ink), 0.0, 1.0)
    a[a < cut] = 0.0
    return a


def save_mask(name, a):
    out = (np.clip(a, 0, 1) * 255.0 + 0.5).astype(np.uint8)
    Image.fromarray(out, "L").save(os.path.join(OUT, name + ".png"))


def alpha_from_strip(path, box):
    """从补充参考票面的小字裁片提取字形（局部白纸底）。"""
    arr = np.array(Image.open(path).convert("RGB"))
    x1, y1, x2, y2 = box
    rgb = arr[y1:y2, x1:x2].astype(np.float32)
    gray = rgb[..., 0] * .299 + rgb[..., 1] * .587 + rgb[..., 2] * .114
    bg = float(np.percentile(gray, 95))
    a = np.clip((bg - gray) / (bg - 35.0), 0.0, 1.0)
    a[a < 0.10] = 0.0
    ys, xs = np.where(a > 0.18)
    if len(xs) == 0:
        raise RuntimeError("补充参考中未提取到字形: %s %s" % (path, box))
    return a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def normalized_extra_glyph(ch, info):
    """按原字形比例缩放到底图 34px 字高，仅做墨色阈值校准。"""
    path = os.path.join(REF_DIR, info["strip"])
    a = alpha_from_strip(path, info["box"])
    h, w = a.shape
    img = Image.fromarray(np.uint8(np.clip(a * 255.0, 0, 255)))
    target_h = int(info.get("target_h", 34))
    target_w = max(1, int(round(w * target_h / float(h))))
    img = img.resize((target_w, target_h), Image.LANCZOS)
    z = np.array(img).astype(np.float32) / 255.0
    t = float(info["threshold"])
    if t > 0:
        z = np.clip((z - t) / (1.0 - t), 0.0, 1.0)
    # 按底图数字的扫描软边与墨量校准新提取的 1/3/7/8。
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
    return z, {
        "source_w": w,
        "source_h": h,
        "target_w": target_w,
        "target_h": target_h,
        "post": post,
    }


def main():
    os.makedirs(OUT, exist_ok=True)
    arr = np.array(Image.open(SRC).convert("RGB"))
    # 1280 归一坐标测量后放大的原生 3264 坐标：
    # 右半段（固定字母/星号）最清晰，数字从左到右单独切分。
    boxes = {
        "*": (752, 482, 765, 495),
        "Z": (699, 478, 727, 512),
        "C": (727, 478, 751, 512),
        "0": (576, 479, 596, 513),
        "2": (597, 479, 617, 512),
        "4": (555, 479, 575, 512),
        "5": (660, 478, 680, 512),
        "6": (533, 479, 553, 513),
        "9": (618, 478, 638, 512),
    }
    alphas = {ch: alpha_from_box(arr, box) for ch, box in boxes.items()}
    # 原票面有两个 9，对齐后平均可减少扫描噪点。
    nine2 = alpha_from_box(arr, (639, 478, 659, 512))
    if alphas["9"].shape == nine2.shape:
        alphas["9"] = (alphas["9"] + nine2) / 2.0
    extra_meta = {}
    for ch, info in EXTRA.items():
        g, meta = normalized_extra_glyph(ch, info)
        alphas[ch] = g
        extra_meta[ch] = meta

    for ch, a in alphas.items():
        save_mask("star" if ch == "*" else ch, a)

    missing = []
    # 空格步进校准：让 7 位数字 + 两位空格的 9 字格整体右端
    # 对齐底图里 ZC* 的原始位置（右侧 Z 可见左边界 x=699）。
    adv = {"*": 11.0, "Z": 28.0, "C": 24.5, " ": 8.0}
    # 非数字（字母/星号/空格）沿用底图字位；数字区按底图固定字格居中，
    # 不使用统一墨迹间隙，保持原票面的字格节奏。
    for d in "0123456789":
        adv[d] = 21.2
    tops = {"*": 4, "Z": 0, "C": 0}
    for d in "0123456789":
        # 行高 35、字格底边 34：h34→top 0，h33→top 1，使数字与 Z/C 底端对齐。
        tops[d] = 34 - alphas[d].shape[0]
    files = {"*": "star.png", "Z": "Z.png", "C": "C.png"}
    for d in "0123456789":
        files[d] = d + ".png"
    metrics = {
        "line_h": 35,
        "advances": adv,
        "tops": tops,
        "files": files,
        "missing_digits": missing,
        "digit_cell": 21.2,
        "note": "许瑞表2011版左上小字；底图提取 0/2/4/5/6/9 及字母星号，1 取自 11552855、3/7/8 取自 09_8377974，数字0-9已补齐；数字按底图固定字格居中排版",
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
            "target_width": extra_meta[ch]["target_w"],
            "target_height": extra_meta[ch]["target_h"],
            "threshold": info["threshold"],
            "post": extra_meta[ch].get("post", {}),
            "source_glyph_size": [extra_meta[ch]["source_w"], extra_meta[ch]["source_h"]],
        }
    prov = {
        "source": SRC,
        "source_size": [arr.shape[1], arr.shape[0]],
        "glyphs": {ch: list(box) for ch, box in boxes.items()},
        "nine_averaged_from": [[618, 478, 638, 512], [639, 478, 659, 512]],
        "extra_sources": extra_prov,
        "missing_digits": missing,
    }
    with open(os.path.join(OUT, "provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(prov, fh, ensure_ascii=False, indent=2)
    print("glyphs:", ", ".join(sorted(alphas)))
    print("missing digits:", ", ".join(missing) if missing else "none")
    print("out:", OUT)


if __name__ == "__main__":
    main()
