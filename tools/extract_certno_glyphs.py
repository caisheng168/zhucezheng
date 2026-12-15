# -*- coding: utf-8 -*-
"""提取右上角商标注册证号（宋体数字）位图字形。

来源：
  - 63262117 / 63266386（2152x3078 高清正式证）：数字 6/3/2/1/7/8
  - 46452244（2438x3275 电子版，带浅水印）：数字 4/5
  - assets/cert/template.jpg（69964742）：数字 9
  - 63262117 的注册日期行（2022年09月14日）：数字 0（右上参考里无 0）

输出：assets/cert/glyphs_no/{0..9}.png（25px 高）、metrics.json、provenance.json
用法：python tools/extract_certno_glyphs.py
"""
import os
import json
import numpy as np
from PIL import Image

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REF_DIR = r"E:\BaiduSyncdisk\0DHQ专用文件夹\2026.12\定兴12.8定金1.1W天猫杏花村\开店品牌资质"
OUT = os.path.join(BASE, "assets", "cert", "glyphs_no")
TARGET_H = 25

REFS = [
    ("63262117", "33类御淳天酱商标注册证.jpg", "63262117", (1640, 120, 1920, 190), True),
    ("63266386", "33类淳澜贡商标注册证.jpg", "63266386", (1640, 120, 1920, 190), True),
    ("46452244", "微信图片_20261109155412_135_112.jpg", "46452244", (1750, 120, 2035, 190), False),
]


def digit_runs(im, box, expected, threshold=175):
    a = np.array(im.crop(box))
    ink = a < threshold
    rows = np.where(ink.sum(1) > 1)[0]
    if len(rows) == 0:
        raise RuntimeError("区域无墨迹: %s" % (box,))
    # 取主行带
    blocks = []
    st = prev = rows[0]
    for y in rows[1:]:
        if y == prev + 1:
            prev = y
        else:
            blocks.append((st, prev))
            st = y
        prev = y
    blocks.append((st, prev))
    b = max(blocks, key=lambda t: t[1] - t[0])
    band = ink[b[0]:b[1] + 1]
    xs = np.where(band.sum(0) > 0)[0]
    runs = []
    st = prev = xs[0]
    for x in xs[1:]:
        if x == prev + 1:
            prev = x
        else:
            runs.append((st, prev))
            st = x
        prev = x
    runs.append((st, prev))
    if len(runs) != expected:
        raise RuntimeError("切分数量不对 %s: %d != %d" % (box, len(runs), expected))
    y0 = box[1] + b[0]
    y1 = box[1] + b[1]
    return [(box[0] + r0, box[0] + r1) for r0, r1 in runs], y0, y1


def alpha_of(im, x0, y0, x1, y1, clean):
    raw = np.array(im.crop((x0, y0, x1 + 1, y1 + 1))).astype(np.float32)
    alpha = np.clip((250.0 - raw) / 225.0, 0, 1)
    if clean:
        alpha[alpha < 0.05] = 0.0
    else:
        # 电子版带浅灰水印：去掉低透明度噪点，再拉回笔画
        alpha[alpha < 0.20] = 0.0
        alpha = np.clip((alpha - 0.10) / 0.85, 0, 1)
    return alpha


def tight(mask, thresh=0.06):
    ys, xs = np.where(mask > thresh)
    if len(xs) == 0:
        raise RuntimeError("空字形")
    return mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def resize_h(mask, h):
    w = max(1, int(round(mask.shape[1] * h / float(mask.shape[0]))))
    im = Image.fromarray(np.clip(mask * 255.0, 0, 255).astype(np.uint8))
    return np.array(im.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255.0


def main():
    os.makedirs(OUT, exist_ok=True)
    occ = {}
    prov = {}
    for name, fn, text, box, clean in REFS:
        path = os.path.join(REF_DIR, fn)
        if not os.path.exists(path):
            raise SystemExit("缺少参考图: " + path)
        im = Image.open(path).convert("L")
        runs, y0, y1 = digit_runs(im, box, len(text))
        prov[name] = {"file": fn, "y0": int(y0), "y1": int(y1),
                      "runs": [[int(a), int(b)] for a, b in runs], "text": text}
        for ch, (x0, x1) in zip(text, runs):
            a = alpha_of(im, x0, y0, x1, y1, clean)
            occ.setdefault(ch, []).append(a)

    # 模板 69964742 的 9（右上角证号字体，原图 1280 尺寸）
    tmpl = np.array(Image.open(os.path.join(BASE, "assets", "cert", "template.jpg")).convert("L"))
    # x=1009..1023 是第一个 9；y=79..103（25 行）
    a9 = alpha_of(Image.fromarray(tmpl), 1009, 79, 1023, 103, True)
    a9 = tight(a9)
    a9 = resize_h(a9, TARGET_H)
    occ["9_tmpl"] = [a9]

    # 日期行 0（63262117 左侧日期 2022年09月14日，x=410..432，y=2563..2598）
    im_ref = Image.open(os.path.join(REF_DIR, REFS[0][1])).convert("L")
    a0 = alpha_of(im_ref, 410, 2563, 432, 2598, True)
    a0 = tight(a0)
    a0 = resize_h(a0, TARGET_H)
    occ["0_date"] = [a0]

    # 选择来源
    pick = {
        "1": "63262117", "2": "63262117", "3": "63262117", "4": "46452244",
        "5": "46452244", "6": "63262117", "7": "63262117", "8": "63266386",
        "9": "9_tmpl", "0": "0_date",
    }
    # 优先被选中的来源，否则取高清来源的第一份
    chosen = {}
    for ch in "0123456789":
        src = pick[ch]
        if src in ("9_tmpl", "0_date"):
            chosen[ch] = occ[src][0]
        else:
            # 每个来源单独存一份出现列表；为了简单，从 REFS 按来源重新收集处处理
            pass

    # 重新按来源收集单个 glyph，便于按 pick 选择
    glyph_by_ref = {}
    for name, fn, text, box, clean in REFS:
        im = Image.open(os.path.join(REF_DIR, fn)).convert("L")
        runs, y0, y1 = digit_runs(im, box, len(text))
        for ch, (x0, x1) in zip(text, runs):
            a = alpha_of(im, x0, y0, x1, y1, clean)
            glyph_by_ref.setdefault(name, {}).setdefault(ch, []).append(a)

    for ch in "0123456789":
        src = pick[ch]
        if src in ("9_tmpl", "0_date"):
            g = occ[src][0]
        else:
            lst = glyph_by_ref[src].get(ch)
            if not lst:
                raise SystemExit("来源 %s 没有数字 %s" % (src, ch))
            g = lst[0]
            g = tight(g)
            g = resize_h(g, TARGET_H)
        chosen[ch] = g
        Image.fromarray(np.clip(g * 255.0, 0, 255).astype(np.uint8)).save(
            os.path.join(OUT, ch + ".png"))

    meta = {
        "line_h": TARGET_H,
        "scale": 1.0,
        "advances": {ch: 18.0 for ch in "0123456789"},
        "note": "0=日期行字体，9=template.jpg，4/5=46452244 电子版，其余=高清参考",
    }
    with open(os.path.join(OUT, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(OUT, "provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(prov, fh, ensure_ascii=True, indent=1)
    print("certno glyphs saved to", OUT)


if __name__ == "__main__":
    main()
