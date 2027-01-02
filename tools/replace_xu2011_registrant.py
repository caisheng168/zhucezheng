# -*- coding: utf-8 -*-
"""许瑞表旧版样本第五区域：把“注册人”改为参考票面 4570381 的单位名称。

只替换“注册人”右侧的名称，左侧标签保持原票面像素。
纸面用调和方法重建，字体沿用第四区相同的宋体与墨色处理。
这是 4570381 专用链路的一步，不是通用自动模板；许瑞表 V2 的模板配置
仅覆盖区域一/二并标记 partial，其余区域按 replace_xu2011_* 链路处理。

固定版位（来自原底版与参考票面比例复核，不随文字长度换行或重算）：
- 原底版“注册人”标签墨迹：x=187..515，y=3120..3199；
- 原底版单位名称墨迹：x=579..1528，y=3126..3186，高 61px；
- 参考票面 4570381 的单位名称按版面比例放大后：约 x=578..1715，
  宽约 1140px，高约 59–61px，因此名称框固定为 x=579, y=3126,
  w=1140, h=61，单行绘制，禁止自动换行。
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from replace_xu2011_goods import (
    FONT_PATH,
    INK_COLOR,
    LABEL_FONT,
    PREVIEW_DIR,
    text_mask,
)
from replace_xu2011_logo import clean_old_logo

DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_xu2011_goods4570381.png")
DEFAULT_REF = r"E:\BaiduSyncdisk\1抖音经销商原版资料\赖茅\4570381.png"
DEFAULT_OUT = os.path.join(ROOT, "assets", "cert", "out_xu2011_registrant4570381.png")

NAME = "中国贵州茅台酒厂（集团）有限责任公司"
CLEAN_REGION = (560, 3100, 1720, 3220)
TEXTURE_SOURCE = (560, 3230, 1720, 3350)
# 固定名称版位：x=579, y=3126, w=1140, h=61；单行绘制，不自动换行/重算。
TEXT_BOX = (579, 3126, 1140, 61)
FONT_SIZE = 64
STROKE = 0
# 纸上打印质感参数：轻微油墨扩散、纸纤维调制、墨色不匀与吸收边缘。
BLUR = 0.55
GAMMA = 0.88
PRINT_OPACITY = 0.96
PRINT_GRAIN = 0.13
PRINT_NOISE = 0.032
PRINT_EDGE = 0.07
PRINT_HALO = 0.07
PRINT_LOWFREQ = 0.045
PRINT_SEED = 20270102


def _smooth_noise(shape, sigma, seed):
    """固定种子的低频/中频纹理噪声，范围约 [-1, 1]。"""
    rng = np.random.default_rng(seed)
    r = rng.normal(0.0, 1.0, shape).astype(np.float32)
    im = Image.fromarray(np.clip(r * 40.0 + 128.0, 0, 255).astype(np.uint8), "L")
    im = im.filter(ImageFilter.GaussianBlur(sigma))
    return (np.asarray(im).astype(np.float32) - 128.0) / 40.0


def paste_print_alpha(img, mask, x, y, width, height, seed=PRINT_SEED,
                      blur=None, gamma=None, opacity=None, halo=None,
                      edge=None, grain_strength=None, noise_strength=None,
                      lowfreq_strength=None, ink_color=None):
    """把文字遮罩压到纸面上，模拟油墨吃进纸纤维的打印质感。

    覆盖层不直接盖死底色：纸纹明暗、细颗粒和低频墨色差共同调制墨量，
    笔画边缘保留轻微扩散与纸面吸收晕影，避免出现纯色“贴字”感。
    """
    blur = BLUR if blur is None else blur
    gamma = GAMMA if gamma is None else gamma
    opacity = PRINT_OPACITY if opacity is None else opacity
    halo = PRINT_HALO if halo is None else halo
    edge = PRINT_EDGE if edge is None else edge
    grain_strength = PRINT_GRAIN if grain_strength is None else grain_strength
    noise_strength = PRINT_NOISE if noise_strength is None else noise_strength
    lowfreq_strength = PRINT_LOWFREQ if lowfreq_strength is None else lowfreq_strength

    bg = np.asarray(img.crop((x, y, x + width, y + height)).convert("RGB")).astype(np.float32)
    a0 = np.asarray(mask.filter(ImageFilter.GaussianBlur(blur))).astype(np.float32) / 255.0
    a0 = np.power(a0, gamma)

    lum = bg.mean(axis=2)
    lum_s = np.asarray(
        Image.fromarray(np.clip(lum, 0, 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(2.0))
    ).astype(np.float32)
    paper_hp = np.clip((lum - lum_s) / 18.0, -1.0, 1.0)

    grain = _smooth_noise((height, width), 0.55, seed + 11)
    fine = _smooth_noise((height, width), 0.25, seed + 12)
    lowfreq = _smooth_noise((height, width), 9.0, seed + 13)

    density = opacity * (
        1.0 + grain_strength * paper_hp + noise_strength * grain * 0.5 + lowfreq_strength * lowfreq
    )
    edge_a = 4.0 * a0 * (1.0 - a0)
    a_eff = a0 * (0.96 + 0.04 * fine) + edge * edge_a * _smooth_noise((height, width), 0.45, seed + 14)
    a_eff = np.clip(a_eff * density, 0.0, 1.0)

    # 轻微油墨向纸纤维扩散的吸收边，只在笔画外侧叠加很淡的一圈。
    halo_a = np.asarray(mask.filter(ImageFilter.GaussianBlur(2.2))).astype(np.float32) / 255.0
    halo_a = np.clip(halo_a - a0, 0.0, 1.0) * halo
    a_tot = np.clip(a_eff + halo_a, 0.0, 1.0)

    ink_base = INK_COLOR if ink_color is None else ink_color
    ink = np.array(ink_base, dtype=np.float32)[None, None, :] + (2.8 * lowfreq)[..., None] + (1.2 * grain[..., None])
    ink = np.clip(ink, 0.0, 255.0)
    out = bg * (1.0 - a_tot[..., None]) + ink * a_tot[..., None]
    img.paste(Image.fromarray(np.clip(out, 0.0, 255.0).astype(np.uint8), "RGB"), (x, y))


def build_preview(base_path, out_path):
    base = Image.open(base_path).convert("RGB")
    out = clean_old_logo(
        base, CLEAN_REGION, TEXTURE_SOURCE,
        sigma=20.0, feather=20, tex_blur=10.0,
        nx=64, ny=42, iters=6000,
    )
    x, y, w, h = TEXT_BOX
    mask = text_mask(NAME, FONT_PATH, FONT_SIZE, w, h, STROKE)
    paste_print_alpha(out, mask, x, y, w, h)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out.save(out_path)
    return base, out


def make_contact_sheet(base, out, ref_path, sheet_path):
    ref = Image.open(ref_path).convert("RGB")
    ref_crop = ref.crop((40, 1040, 650, 1125)).resize((1100, 153), Image.LANCZOS)
    base_crop = base.crop((150, 3080, 1800, 3230))
    out_crop = out.crop((150, 3080, 1800, 3230))
    base_crop = base_crop.resize((1100, round(base_crop.height * 1100 / base_crop.width)), Image.LANCZOS)
    out_crop = out_crop.resize((1100, round(out_crop.height * 1100 / out_crop.width)), Image.LANCZOS)

    label_font = ImageFont.truetype(LABEL_FONT, 24)
    rows = [
        ("参考票面 4570381 注册人", ref_crop),
        ("改前：浙江久加久食品饮料连锁有限公司", base_crop),
        ("改后：中国贵州茅台酒厂（集团）有限责任公司", out_crop),
    ]
    width = 1140
    height = 12 + sum(38 + im.height + 14 for _, im in rows)
    sheet = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(sheet)
    y = 10
    for label, im in rows:
        draw.text((18, y), label, font=label_font, fill=(20, 20, 20))
        y += 34
        sheet.paste(im, (20, y))
        y += im.height + 14
    sheet.save(sheet_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--ref", default=DEFAULT_REF)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--sheet", default=os.path.join(PREVIEW_DIR, "compare_registrant_4570381.png"))
    args = ap.parse_args()

    base, out = build_preview(args.base, args.out)
    make_contact_sheet(base, out, args.ref, args.sheet)
    print("saved:", args.out)
    print("size:", out.size, out.mode)
    print("sheet:", args.sheet)


if __name__ == "__main__":
    main()
