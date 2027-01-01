# -*- coding: utf-8 -*-
"""把许瑞表 2011 版底版中间的旧 LOGO 换成 4570381 参考票面的“赖茅”LOGO。

只做预览：先用同高度空白纸纹无缝克隆旧 LOGO 区域，再按参考票面
字形 alpha 与原票面位置比例贴入竖排 LOGO；不改变其他区域。
这是 4570381 专用链路的一步，不是通用自动模板；许瑞表 V2 在模板索引中
仅登记为 partial 配置，需按顺序运行 replace_xu2011_* 管线补全其余区域。
"""
import argparse
import os

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_xu2011_area2_test.png")
DEFAULT_REF = r"E:\BaiduSyncdisk\1抖音经销商原版资料\赖茅\4570381.png"
DEFAULT_OUT = os.path.join(ROOT, "assets", "cert", "out_xu2011_logo4570381.png")
PREVIEW = os.path.join(ROOT, "assets", "cert", "xu_ruibiao_2011")


def smooth1(a, sig):
    r = int(sig * 4)
    xs = np.arange(-r, r + 1)
    k = np.exp(-xs * xs / (2.0 * sig * sig))
    k /= k.sum()
    out = np.zeros_like(a)
    for c in range(3):
        if len(a) > len(k):
            out[:, c] = np.convolve(a[:, c], k, mode="same")
            out[:r, c] = a[:r, c]
            out[-r:, c] = a[-r:, c]
        else:
            out[:, c] = a[:, c]
    return out


def clean_old_logo(img, region, source_box, sigma=20.0, feather=20,
                   tex_blur=10.0, nx=64, ny=42, iters=6000):
    """调和方法重建纸面低频，再叠加同高度页面的纸纹高频。

    纸面的色调由目标区域四周实际纸面做 Dirichlet 调和插值，
    避免直接搬整块左侧纸面时因左右亮度/纹理不同留下矩形影子；
    高频纸纹只从 source_box 取样，保持与底版相同的纸纹结构。
    """
    arr = np.array(img).astype(np.float32)
    x1, y1, x2, y2 = region
    w, h = x2 - x1, y2 - y1
    sx1, sy1, sx2, sy2 = source_box
    if (sx2 - sx1, sy2 - sy1) != (w, h):
        raise ValueError("纸纹样本尺寸必须与目标区域一致")

    # 目标区域四边纸面的低频颜色（避开 1px 边界处可能的扫描噪点）。
    top = smooth1(arr[y1 - 1, x1:x2], sigma)
    bot = smooth1(arr[y2, x1:x2], sigma)
    left = smooth1(arr[y1:y2, x1 - 1], sigma)
    right = smooth1(arr[y1:y2, x2], sigma)

    def sample1(a, n):
        idx = np.linspace(0, len(a) - 1, n + 1)
        return np.stack(
            [np.interp(idx, np.arange(len(a)), a[:, c]) for c in range(3)], axis=-1
        ).astype(np.float32)

    tt, bb = sample1(top, nx), sample1(bot, nx)
    ll, rr = sample1(left, ny), sample1(right, ny)
    g = np.zeros((ny + 1, nx + 1, 3), np.float32)
    u = np.linspace(0, 1, nx + 1)[None, :, None]
    v = np.linspace(0, 1, ny + 1)[:, None, None]
    g[:] = (
        (1 - v) * tt[None, :, :]
        + v * bb[None, :, :]
        + (1 - u) * ll[:, None, :]
        + u * rr[:, None, :]
    )
    g[0, :], g[-1, :], g[:, 0], g[:, -1] = tt, bb, ll, rr
    g[0, 0] = (tt[0] + ll[0]) / 2
    g[0, -1] = (tt[-1] + rr[0]) / 2
    g[-1, 0] = (bb[0] + ll[-1]) / 2
    g[-1, -1] = (bb[-1] + rr[-1]) / 2
    for _ in range(iters):
        g[1:-1, 1:-1] = 0.25 * (
            g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
        )
    base = np.stack(
        [
            np.array(
                Image.fromarray(g[..., c], mode="F").resize((w, h), Image.BILINEAR),
                dtype=np.float32,
            )
            for c in range(3)
        ],
        axis=-1,
    )

    # 只保留同高度干净纸面的高频纹理；零均值，避免产生整块亮度偏移。
    src_img = img.crop(source_box).convert("RGB")
    src = np.array(src_img).astype(np.float32)
    low = np.array(
        src_img.filter(ImageFilter.GaussianBlur(float(tex_blur)))
    ).astype(np.float32)
    tex = src - low
    fill = np.clip(base + tex, 0, 255)

    yy, xx = np.ogrid[:h, :w]
    dist = np.minimum.reduce(
        [
            np.broadcast_to(yy + 1, (h, w)),
            np.broadcast_to(h - yy, (h, w)),
            np.broadcast_to(xx + 1, (h, w)),
            np.broadcast_to(w - xx, (h, w)),
        ]
    ).astype(np.float32)
    a = np.clip(dist / float(max(1, feather)), 0.0, 1.0)[..., None]
    orig = arr[y1:y2, x1:x2]
    arr[y1:y2, x1:x2] = orig * (1 - a) + fill * a
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def logo_alpha(ref_path):
    ref = Image.open(ref_path).convert("RGB")
    # 参考票面中间竖排“赖茅”的墨迹区域（原图坐标）。
    crop = ref.crop((454, 447, 570, 725))
    r = np.array(crop).astype(np.float32)
    gray = r[..., 0] * 0.299 + r[..., 1] * 0.587 + r[..., 2] * 0.114
    bg = float(np.percentile(gray, 92))
    ink = float(np.percentile(gray, 1))
    al = np.clip((bg - gray) / (bg - ink), 0.0, 1.0)
    al[al < 0.12] = 0.0
    ys, xs = np.where(al > 0.20)
    al = al[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return al


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--ref", default=DEFAULT_REF)
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args()
    os.makedirs(os.path.dirname(args.out), exist_ok=True)

    base = Image.open(args.base).convert("RGB")
    old = base.copy()
    # 旧“久加久 / JOIN & JOY”与纸纹样本（同 y 高度、左侧空白纸）。
    clean = clean_old_logo(
        base,
        [1040, 1430, 2060, 2060],
        [130, 1430, 1150, 2060],
    )

    al = logo_alpha(args.ref)
    mask = Image.fromarray(np.uint8(np.clip(al, 0, 1) * 255.0), "L")
    # 参考比例映射到 3264×4491 底版；目标中心与 4570381 票面一致。
    th = int(round(al.shape[0] * 4491.0 / 1525.0))
    tw = int(round(al.shape[1] * th / float(al.shape[0])))
    cx = int(round(511.5 * 3264.0 / 1073.0))
    ty = int(round(453.0 * 4491.0 / 1525.0))
    px = cx - tw // 2
    mask = mask.resize((tw, th), Image.LANCZOS)
    # 参考扫描分辨率较低，轻锐化补偿 3 倍放大后的软边。
    mask = mask.filter(ImageFilter.UnsharpMask(radius=2, percent=70, threshold=2))

    # 与底版旧 LOGO 的墨色接近，避免出现参考扫描的棕褐色偏。
    ink = (48, 49, 46)
    out = clean.copy()
    out.paste(Image.new("RGB", (tw, th), ink), (px, ty), mask)
    out.save(args.out)

    # 预览与对照图
    out.resize((1280, int(round(out.height * 1280.0 / out.width))), Image.LANCZOS).save(
        os.path.join(PREVIEW, "full_logo4570381_preview.jpg"), quality=90
    )
    box = (1000, 1250, 2100, 2200)
    sheet = Image.new("RGB", (1000, 1500), "white")
    from PIL import ImageDraw, ImageFont

    font = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", 22)
    d = ImageDraw.Draw(sheet)
    c1 = old.crop(box).resize((800, 691), Image.LANCZOS)
    c2 = out.crop(box).resize((800, 691), Image.LANCZOS)
    d.text((20, 12), "原底版 LOGO（久加久 / JOIN & JOY）", font=font, fill="black")
    sheet.paste(c1, (100, 45))
    d.text((20, 748), "替换为 4570381「赖茅」LOGO", font=font, fill="black")
    sheet.paste(c2, (100, 781))
    sheet.save(os.path.join(PREVIEW, "compare_logo_4570381.png"))
    print("saved", args.out, "logo", (tw, th), "at", (px, ty))


if __name__ == "__main__":
    main()
