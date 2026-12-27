# -*- coding: utf-8 -*-
"""从参考注册证提取左上小字用到的位图字形（TMZC + 0-9 + 星号）。

用法:
    python tools/extract_code_glyphs.py [参考目录]

产出:
    assets/cert/glyphs/{T,M,Z,C,D,0..9,star}.png  灰度 alpha 掩码，行高 24px
    assets/cert/glyphs/metrics.json               字距/缩放/星号间距
    assets/cert/glyphs/provenance.json            来源图与切分位置

参考图建议用 2152x3078 的原图（目录里 33类御淳天酱商标注册证.jpg、
33类淳澜贡商标注册证.jpg），数字 5/9 只有电子版 46452244 那张有。
"""
import os
import sys
import json
import numpy as np
from PIL import Image

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_REF_DIR = r"E:\BaiduSyncdisk\0DHQ专用文件夹\2026.12\定兴12.8定金1.1W天猫杏花村\开店品牌资质"
OUT = os.path.join(BASE, "assets", "cert", "glyphs")

REFS = [
    ("63262117", "33类御淳天酱商标注册证.jpg", "TMZC63262117D01T221004", True),
    ("63266386", "33类淳澜贡商标注册证.jpg", "TMZC63266386D01T221004", True),
    ("46452244", "微信图片_20261109155412_135_112.jpg", "TMZC46452244D01T210219", False),
]
PREFERRED = {
    "T": "63262117", "M": "63262117", "Z": "63262117", "C": "63262117",
    "D": "63262117", "*": "63262117", "0": "63262117", "1": "63262117",
    "2": "63262117", "3": "63262117", "4": "63262117", "6": "63262117",
    "7": "63262117", "8": "63266386", "5": "46452244", "9": "46452244",
}
LINE_H = 24
SCALE = 1280.0 / 2152.0
STAR_GAP_LEFT = 3
STAR_GAP_RIGHT = 4


def find_line(im, text):
    """在高清参考图左上区域定位小字行，并返回每个字符的水平 run。"""
    W, H = im.size
    sx, sy = W / 1280.0, H / 1831.0
    x1, x2 = int(55 * sx), int(430 * sx)
    y1, y2 = int(105 * sy), int(138 * sy)
    a = np.array(im.crop((x1, y1, x2, y2)))
    ink = a < 170
    # 去掉蓝色边框（贯穿整个裁剪高度的列）
    ink[:, ink.sum(0) > ink.shape[0] * 0.75] = False
    rows = ink.sum(1)
    ys = np.where(rows > 3)[0]
    if len(ys) == 0:
        raise RuntimeError("找不到小字行: %s" % text)
    blocks = []
    st = prev = ys[0]
    for y in ys[1:]:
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
    chars = "*" + text + "*"
    if len(runs) != len(chars):
        raise RuntimeError("切分数量不对 %s: %d != %d" % (text, len(runs), len(chars)))
    return x1, y1, b, runs, chars


def main():
    ref_dir = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_REF_DIR
    os.makedirs(OUT, exist_ok=True)
    occ = {}
    prov = {}
    pairs = {}
    for name, fn, text, clean in REFS:
        path = os.path.join(ref_dir, fn)
        if not os.path.exists(path):
            raise SystemExit("缺少参考图: " + path)
        im = Image.open(path).convert("L")
        x1, y1, b, runs, chars = find_line(im, text)
        lh = b[1] - b[0] + 1
        y0 = y1 + b[0]
        prov[name] = {
            "file": fn,
            "lh": int(lh),
            "y0": int(y0),
            "runs": [[int(x1 + a), int(x1 + c)] for a, c in runs],
            "chars": chars,
        }
        for i, ch in enumerate(chars):
            rx1, rx2 = runs[i]
            raw = np.array(im.crop((x1 + rx1, y0, x1 + rx2 + 1, y0 + lh))).astype(np.float32)
            alpha = np.clip((250.0 - raw) / 225.0, 0, 1)
            if clean:
                alpha[alpha < 0.05] = 0.0
            else:
                # 电子版有水印：阈值去掉浅灰水印，再把字形对比拉回来
                alpha[alpha < 0.22] = 0.0
                alpha = np.clip((alpha - 0.12) / 0.82, 0, 1)
            adv = None
            if i < len(runs) - 1:
                adv = int(runs[i + 1][0] - runs[i][0])
            occ.setdefault(ch, []).append({
                "ref": name, "alpha": alpha, "adv": adv,
            })
        # 记录相邻字符的起点差（字符对字距），还原票面 TMZC/D01T 等组合的紧排
        for i in range(1, len(chars) - 1):
            if chars[i] == "*" or chars[i + 1] == "*":
                continue
            key = chars[i:i + 2]
            pairs.setdefault(key, []).append(
                (name, runs[i + 1][0] - runs[i][0])
            )

    advances = {}
    for ch, lst in occ.items():
        if ch == "*":
            continue
        if ch in ("5", "9"):
            vals = [g["adv"] for g in lst if g["adv"] is not None]
        else:
            vals = [g["adv"] for g in lst if g["adv"] is not None and g["ref"] != "46452244"]
        if not vals:
            vals = [g["adv"] for g in lst if g["adv"] is not None]
        advances[ch] = float(np.mean(vals))
        pick = None
        for g in lst:
            if g["ref"] == PREFERRED.get(ch):
                pick = g
                break
        if pick is None:
            pick = lst[0]
        if ch != "*":
            Image.fromarray(np.clip(pick["alpha"] * 255.0, 0, 255).astype(np.uint8)).save(
                os.path.join(OUT, "%s.png" % ch))
    advances["*"] = float(11 + STAR_GAP_LEFT)  # 占位；排版时另按星号间距处理
    # 六处参考星号（左右各三张）先紧裁、左上对齐平均，降低扫描噪点；渲染时再乘 star_boost。
    star_trim = []
    for g in occ["*"]:
        a = g["alpha"]
        ys, xs = np.where(a > 0.02)
        if len(ys):
            star_trim.append(a[ys.min():ys.max() + 1, xs.min():xs.max() + 1])
    if star_trim:
        mh = max(t.shape[0] for t in star_trim)
        mw = max(t.shape[1] for t in star_trim)
        acc = np.zeros((mh, mw), np.float32)
        for t in star_trim:
            acc[:t.shape[0], :t.shape[1]] += t
        avg = acc / float(len(star_trim))
        star_canvas = np.zeros((LINE_H, mw), np.float32)
        star_canvas[:mh, :mw] = avg
        Image.fromarray(np.clip(star_canvas * 255.0, 0, 255).astype(np.uint8)).save(
            os.path.join(OUT, "star.png"))

    pair_advances = {}
    for key, vals in pairs.items():
        clean_vals = [v for name, v in vals if name != "46452244"]
        use = clean_vals or [v for _, v in vals]
        pair_advances[key] = float(np.mean(use))

    # 11：21*0.5948=12.49px，栅格化后相邻起点差会落到 13px；
    # 略收 1px，保持参考票面 12px 的 1/1 间距。
    if "11" in pair_advances:
        pair_advances["11"] = 20.0

    # 全字符间距审计：C4/C5/C7 在小字行经全局字距补偿后曾挤到 ~1px 甚至连字，
    # 02 在手写表 21px 步进 + 全局补偿下也曾落到 1px；统一补到 23px 原生步进，
    # 使 100 种数字组合批量渲染都保持清晰独立、无连字。
    for _pair, _step in (("C4", 23.0), ("C5", 23.0), ("C7", 23.0), ("02", 23.0)):
        if pair_advances.get(_pair, 0.0) < _step:
            pair_advances[_pair] = _step

    meta = {
        "line_h": LINE_H,
        "scale": SCALE,
        "star_gap_left": STAR_GAP_LEFT,
        "star_gap_right": STAR_GAP_RIGHT,
        "advances": advances,
        "pair_advances": pair_advances,
        "digit_gap": 4.0,
        "star_boost": 1.35,
        "target_width": 496.0,
    }
    with open(os.path.join(OUT, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(OUT, "provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(prov, fh, ensure_ascii=True, indent=1)
    print("glyphs:", ", ".join(sorted(occ)))
    print("saved to", OUT)


if __name__ == "__main__":
    main()
