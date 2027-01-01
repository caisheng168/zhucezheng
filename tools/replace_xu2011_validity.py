# -*- coding: utf-8 -*-
"""许瑞表旧版样本第七区域：把“注册有效期限”的日期改为参考票面 4570381。

只替换日期数字，保留左侧“注册有效期限”、中文年月日/自公元/至、签名和红章。
数字按原底版的固定字位写死；原底版与签名相连且目标不变的“0”保留原像素。
这是 4570381 专用链路的一步，不是通用自动模板；许瑞表 V2 的模板配置
仅覆盖区域一/二并标记 partial，其余区域按 replace_xu2011_* 链路处理。
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from replace_xu2011_goods import FONT_PATH, LABEL_FONT, PREVIEW_DIR
from replace_xu2011_registrant import paste_print_alpha

DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_xu2011_address4570381.png")
DEFAULT_OUT = os.path.join(ROOT, "assets", "cert", "out_xu2011_validity4570381.png")
DEFAULT_REF = r"E:\BaiduSyncdisk\1抖音经销商原版资料\赖茅\4570381.png"
PREVIEW = os.path.join(PREVIEW_DIR, "compare_validity_4570381.png")

FONT_SIZE = 64  # 宋体 64、无描边，墨迹高约 45px，与原底版日期字高一致
STROKE = 0

# 清理旧数字的区域。只清数字所在小块，留给中文、签名、红章原像素。
# 起始年第 1、2 位（20）与签名顶部相交：清理到 y=3831，随后把签名顶端按原像素恢复。
CLEAN_BOXES = (
    (1004, 3770, 1074, 3831, 2),   # 起始年第 1、2 位（20）
    (1074, 3770, 1134, 3842, 2),   # 起始年第 3、4 位（11）
    (1221, 3770, 1298, 3842, 2),   # 起始月（08）
    (1384, 3770, 1428, 3827, 2),   # 起始日第 1 位；3827 起为签名，保留
    (1420, 3770, 1460, 3842, 2),   # 起始日第 2 位（7）
    (1858, 3770, 1930, 3842, 2),   # 结束年第 3、4 位（21）
    (2015, 3770, 2094, 3842, 2),   # 结束月（08）
    (2176, 3770, 2256, 3842, 2),   # 结束日（06；右侧红章随后用红墨遮罩还原）
)
# 同高纸纹来源：日期行上方空白带（已核对无文字/红章）。
TEXTURE_Y = 3580

# (数字串, 固定墨迹左边界, 固定墨迹上边界)；坐标直接写死，不按文本长度重算。
DIGITS = (
    ("20", 1010, 3787),   # 起始年前两位也重新渲染，保持与 07 一致的宋体和墨色
    ("07", 1074, 3787),   # 2007 的后两位
    ("11", 1232, 3787),
    ("14", 1393, 3787),
    ("17", 1863, 3784),   # 后半段票面基线比前半段高 3px
    ("11", 2023, 3784),
    ("13", 2184, 3784),
)
# 起始年 20 下方签名顶端：只在新数字区域上方恢复签名笔画原像素，避免残留旧数字。
SIGNATURE_TOP_SPANS = {
    # y≤3825 的深色是原数字 2 右下衬线，不恢复；签名顶端从 y=3826 的墨点开始。
    3826: (1039, 1046),
    3827: (1038, 1049),
    3828: (1038, 1051),
    3829: (1037, 1053),
    3830: (1035, 1054),
}
# 起始日第 1 位下方的签名：新数字贴完后把签名原始像素恢复在数字之上。
SIGNATURE_KEEP = (1384, 3827, 1418, 3870)
# 结束日右侧红章：清理旧 06 会碰到红章边缘，贴完新数字后按红墨遮罩重绘，避免旧 6 留下黑墨。
SEAL_KEEP = (2176, 3770, 2260, 3842)


def number_mask(text, size=FONT_SIZE):
    """渲染数字串并按实际墨迹裁紧（不拉伸到固定宽度）。"""
    font = ImageFont.truetype(FONT_PATH, size)
    tmp = Image.new("L", (max(120, int(size * len(text) * 1.5)), int(size * 2.2)), 0)
    draw = ImageDraw.Draw(tmp)
    draw.text((20, 10), text, font=font, fill=255, stroke_width=STROKE, stroke_fill=255)
    bbox = tmp.getbbox()
    if bbox is None:
        raise RuntimeError("日期数字渲染为空：%s" % text)
    return tmp.crop(bbox)


def _clean_digit_box(img, box):
    """用同高空白纸纹覆盖数字小块；亮度按周围干净纸面自适应。

    日期行字距很紧，若用边界调和插值，临近的中文/签名笔画会渗进填充区，
    留下灰色晕影。这里只从周围排除墨迹后的纸面取中位色，再叠加空白纸纹。
    """
    x1, y1, x2, y2, feather = box
    w, h = x2 - x1, y2 - y1
    arr = np.array(img).astype(np.float32)

    # 取小块外侧一圈干净纸面的中位色（排除墨迹和红章）。
    pad = 14
    oy1, ox1 = max(0, y1 - pad), max(0, x1 - pad)
    oy2, ox2 = min(arr.shape[0], y2 + pad), min(arr.shape[1], x2 + pad)
    outer = arr[oy1:oy2, ox1:ox2]
    ring = np.ones(outer.shape[:2], dtype=bool)
    ring[y1 - oy1:y2 - oy1, x1 - ox1:x2 - ox1] = False
    gray = outer.mean(axis=2)
    red = outer[..., 0] - outer[..., 1]
    clean = ring & (gray > 195) & (red < 35)
    if clean.sum() < 30:
        clean = ring & (gray > 195)
    local = np.median(outer[clean], axis=0)

    # 同高空白纸纹：从中段空白带取与目标同尺寸的纸面。
    sx = 220 + ((x1 * 37 + y1 * 11) % 520)
    src = arr[TEXTURE_Y:TEXTURE_Y + h, sx:sx + w]
    # 空白纸带只取纸纹，不整块照搬；轻微压低高频毛刺，避免替换块比周围显得更噪。
    src_soft = np.asarray(
        Image.fromarray(np.clip(src, 0, 255).astype(np.uint8), "RGB").filter(ImageFilter.GaussianBlur(0.45))
    ).astype(np.float32)
    src_mix = src * 0.72 + src_soft * 0.28
    src_mean = np.median(src_mix.reshape(-1, src.shape[-1]), axis=0)
    fill = np.clip(src_mix + (local - src_mean)[None, None, :], 0, 255)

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


def _restore_red_seal(out, base, box):
    """按原票面的红墨覆盖度还原红章，去掉与旧数字混在一起的黑墨边。

    红章核心直接沿用原像素；边缘按“红色优势”估计红墨覆盖度，用红章自身的
    标准墨色重新压在清理后的纸面上，避免把旧 6 的黑色残影一起带回来。
    """
    x1, y1, x2, y2 = box
    b = np.asarray(base.crop(box)).astype(np.float32)
    o = np.asarray(out.crop(box)).astype(np.float32)
    redness = b[..., 0] - np.maximum(b[..., 1], b[..., 2])
    a = np.clip((redness - 3.0) / 145.0, 0.0, 1.0)[..., None]
    core = np.clip((redness - 90.0) / 80.0, 0.0, 1.0)[..., None]
    strong = b[redness > 150]
    red_core = np.median(strong, axis=0) if strong.size else np.array([235.0, 66.0, 54.0], np.float32)
    ink = red_core[None, None, :] * (1.0 - core) + b * core
    res = o * (1.0 - a) + ink * a
    out.paste(Image.fromarray(np.clip(res, 0, 255).astype(np.uint8), "RGB"), (x1, y1))


def _restore_signature_top(out, base):
    """恢复起始年 20 底部被新数字盖住的签名顶端笔画（按行限定签名轮廓）。"""
    b = np.asarray(base.convert("RGB"))
    o = np.asarray(out.convert("RGB")).copy()
    g = b.mean(axis=2)
    for y, (x1, x2) in SIGNATURE_TOP_SPANS.items():
        m = g[y, x1:x2] < 205
        o[y, x1:x2][m] = b[y, x1:x2][m]
    out.paste(Image.fromarray(o, "RGB"))


def build(base_path=DEFAULT_BASE, out_path=DEFAULT_OUT):
    base = Image.open(base_path).convert("RGB")
    out = base
    for box in CLEAN_BOXES:
        out = _clean_digit_box(out, box)
    for text, x, y in DIGITS:
        mask = number_mask(text)
        w, h = mask.size
        paste_print_alpha(
            out, mask, x, y, w, h,
            blur=0.9, gamma=0.86, opacity=0.96, halo=0.09,
        )
    _restore_signature_top(out, base)
    out.paste(base.crop(SIGNATURE_KEEP), SIGNATURE_KEEP[:2])
    _restore_red_seal(out, base, SEAL_KEEP)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out.save(out_path)
    return base, out


def make_contact_sheet(base, out, ref_path, sheet_path):
    ref = Image.open(ref_path).convert("RGB")
    ref_crop = ref.crop((25, 1260, 860, 1325)).resize((1100, 86), Image.LANCZOS)
    rows = [("参考票面 4570381 注册有效期限", ref_crop)]
    for label, im in (("改前：原底版注册有效期限", base), ("改后：4570381 注册有效期限", out)):
        c = im.crop((150, 3745, 2380, 3855))
        rows.append((label, c.resize((1100, round(c.height * 1100 / c.width)), Image.LANCZOS)))
    font = ImageFont.truetype(LABEL_FONT, 24)
    sheet = Image.new("RGB", (1140, 12 + sum(38 + im.height + 14 for _, im in rows)), "white")
    draw = ImageDraw.Draw(sheet)
    y = 10
    for label, im in rows:
        draw.text((18, y), label, font=font, fill=(20, 20, 20))
        y += 34
        sheet.paste(im, (20, y))
        y += im.height + 14
    sheet.save(sheet_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--ref", default=DEFAULT_REF)
    ap.add_argument("--sheet", default=PREVIEW)
    args = ap.parse_args()
    base, out = build(args.base, args.out)
    make_contact_sheet(base, out, args.ref, args.sheet)
    print("saved:", args.out)
    print("size:", out.size, out.mode)
    print("sheet:", args.sheet)


if __name__ == "__main__":
    main()
