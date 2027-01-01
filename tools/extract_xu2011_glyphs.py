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
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "assets", "cert", "xu_ruibiao_2011", "template.png")
OUT = os.path.join(ROOT, "assets", "cert", "xu_ruibiao_2011", "glyphs_code")
REF_DIR = os.path.join(ROOT, "assets", "cert", "xu_ruibiao_2011", "refs")

# 底图缺少的数字，从用户补充的同版/相邻版票面小字中提取。
# box 是裁片内坐标（x1,y1,x2,y2，右/下开区间），避开上方条码和相邻字符。
EXTRA = {
    "1": {
        "strip": "xu2011_9210101_text.png",
        "box": (90, 4, 95, 28),
        "origin": (235, 249),
        "original": "03_2012版_第9210101号_局长签发_注册有效期限2012-05-07至2022-05-06.png",
        "size": (1629, 2340),
        "target_w": 10,
        "threshold": 0.0,
    },
    "3": {
        "strip": "xu2011_8835737_text.png",
        "box": (71, 4, 81, 30),
        "origin": (252, 265),
        "original": "许瑞表_2011版_第8835737号_噹噹呀咪_01.png",
        "size": (1722, 2435),
        "target_w": 20,
        "threshold": 0.30,
    },
    "7": {
        "strip": "xu2011_8835737_text.png",
        "box": (94, 4, 104, 30),
        "origin": (252, 265),
        "original": "许瑞表_2011版_第8835737号_噹噹呀咪_01.png",
        "size": (1722, 2435),
        "target_w": 20,
        "threshold": 0.15,
    },
    "8": {
        "strip": "xu2011_8726286_text.png",
        "box": (52, 4, 62, 27),
        "origin": (250, 236),
        "original": "01_2011版_第8726286号_局长签发_注册有效期限2011-11-14至2021-11-13.png",
        "size": (1654, 2338),
        "target_w": 20,
        "threshold": 0.30,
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
    """缩放到底图数字的 34px 高度/20px 字身宽（1 为窄字形 10px），并按阈值校准墨色。"""
    path = os.path.join(REF_DIR, info["strip"])
    a = alpha_from_strip(path, info["box"])
    h, w = a.shape
    img = Image.fromarray(np.uint8(np.clip(a * 255.0, 0, 255)))
    img = img.resize((info["target_w"], 34), Image.LANCZOS)
    z = np.array(img).astype(np.float32) / 255.0
    t = float(info["threshold"])
    if t > 0:
        z = np.clip((z - t) / (1.0 - t), 0.0, 1.0)
    z[z < 0.05] = 0.0
    ys, xs = np.where(z > 0.05)
    return z[ys.min():ys.max() + 1, xs.min():xs.max() + 1], {"source_w": w, "source_h": h}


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
    adv = {"*": 11.0, "Z": 28.0, "C": 24.5, " ": 9.0}
    # 数字按票面 21~22px 的中心距；统一用 21.2，避免个别数字导致不均匀。
    for d in "0123456789":
        adv[d] = 21.2
    tops = {"*": 4, "Z": 0, "C": 0, "0": 1, "2": 1, "4": 1, "5": 0, "6": 1, "9": 0}
    for ch in EXTRA:
        # 新字形按底边对齐到 35px 行高。
        tops[ch] = 35 - alphas[ch].shape[0]
    files = {"*": "star.png", "Z": "Z.png", "C": "C.png"}
    for d in "0123456789":
        files[d] = d + ".png"
    metrics = {
        "line_h": 35,
        "advances": adv,
        "tops": tops,
        "files": files,
        "missing_digits": missing,
        "note": "许瑞表2011版左上小字；底图提取 0/2/4/5/6/9 及字母星号，1/3/7/8 取自补充同版票面，数字0-9已补齐",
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
            "target_width": info["target_w"],
            "threshold": info["threshold"],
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
