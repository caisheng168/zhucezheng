# -*- coding: utf-8 -*-
"""许瑞表旧版样本：把“核定服务项目（第35类）”区替换为 4570381 的“核定使用商品（第33类）”。

预览脚本：只处理商品标题与两行商品文字，底版使用完成前三个区域后的输出。
纸面用调和方法重建；标题中文/括号用同版高清标题字形，正文用宋体按参考票面字位重排。
这是 4570381 专用链路的一步，不是通用自动模板；许瑞表 V2 的模板配置仅覆盖
区域一/二并标记 partial，其余区域按本链路逐个脚本处理。
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from replace_xu2011_logo import clean_old_logo

DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_xu2011_logo4570381.png")
DEFAULT_REF = r"E:\BaiduSyncdisk\1抖音经销商原版资料\赖茅\4570381.png"
DEFAULT_OUT = os.path.join(ROOT, "assets", "cert", "out_xu2011_goods4570381.png")
PREVIEW_DIR = os.path.join(ROOT, "assets", "cert", "xu_ruibiao_2011")
DIGIT_DIR = os.path.join(PREVIEW_DIR, "glyphs_goods")
FONT_PATH = r"C:\Windows\Fonts\simsun.ttc"
LABEL_FONT = r"C:\Windows\Fonts\simhei.ttf"

# 清理范围覆盖原标题和两行旧文字；下方空白纸面作为高频纸纹来源。
CLEAN_REGION = (160, 2250, 2920, 2660)
TEXTURE_SOURCE = (160, 2660, 2920, 3070)

TITLE_PREFIX = "核定使用商品(第 "
TITLE_SUFFIX = " 类)"
# 标题底版使用两位占位排版，保证类别号位数变化时中文/括号位置不动。
TITLE_LAYOUT_TEXT = "核定使用商品(第 33 类)"
TITLE = TITLE_LAYOUT_TEXT
TITLE_BASE_FILE = os.path.join(DIGIT_DIR, "title_base.png")
LINE1 = "果酒（含酒精）；苦味酒；开胃酒；葡萄酒；蒸煮提取物（利口酒和烈酒）；酒（饮料）；含酒精"
LINE2 = "液体；酒精饮料（啤酒除外）；料酒；食用酒精（截止）"

INK_COLOR = (47, 49, 45)
# 标题底版按原底版墨迹尺寸 856×85 放在 x=182,y=2271；正文沿用目标墨迹框。
TITLE_BOX = (182, 2271, 856, 85)
BODY_BOXES = (
    # 目标正文比原底版多字，按参考票面宽度铺到 x=2867/1755；字高原版约 57px，
    # 用 66px 宋体无描边压到 59px，避免 65px 版把字拉得过高过窄。
    (LINE1, 219, 2448, 2648, 59, 66, 0),
    (LINE2, 219, 2530, 1536, 59, 66, 0),
)
TEXT_BLUR = 0.50
TEXT_GAMMA = 0.78
TITLE_BLUR = 0.35
TITLE_GAMMA = 0.92

# 标题数字固定字位（绝对坐标 x, y, w, h）。两位数的两块同高同底线；
# 一位数在两位数所占的同一个数字框内居中。位置直接写死，不随文本宽度重算。
TITLE_DIGIT_SLOTS = {
    1: ((846, 2282, 36, 59),),
    2: ((824, 2282, 36, 59), (868, 2282, 36, 59)),
}
# 标题底版中数字 32 的位置，渲染前清掉，覆盖一位和两位两种情况。
TITLE_DIGIT_CLEAR = (807, 2271, 922, 2355)
DIGIT_BLUR = 0.22
DIGIT_GAMMA = 1.0


def title_for_class(class_no):
    """按类别号生成标题文本；类别号只支持一位或两位数字。"""
    value = str(class_no).strip()
    if not value.isdigit():
        raise RuntimeError("类别号必须是数字：%r" % (class_no,))
    if not 1 <= len(value) <= 2:
        raise RuntimeError("标题类别号只支持一位或两位数字：%r" % (class_no,))
    return "%s%s%s" % (TITLE_PREFIX, value, TITLE_SUFFIX)


def ensure_title_digits(text, slots=None, glyph_dir=DIGIT_DIR):
    """检查标题所需数字位图；缺任何数字立即报错，不生成替代字体。"""
    digits = [ch for ch in text if ch.isdigit()]
    if not 1 <= len(digits) <= 2:
        raise RuntimeError("标题类别号只支持一位或两位数字：%s" % text)
    if slots is None:
        slots = TITLE_DIGIT_SLOTS[len(digits)]
    if len(digits) != len(slots):
        raise RuntimeError(
            "标题数字槽位数量不匹配（数字 %s 个，槽位 %s 个）：%s"
            % (len(digits), len(slots), text)
        )
    missing = sorted({ch for ch in digits if not os.path.exists(os.path.join(glyph_dir, ch + ".png"))})
    if missing:
        raise RuntimeError(
            "位图数字字形缺失（%s）：%s；请补清晰参考图后重新提取，不能用字体替代。"
            % ("、".join(missing), glyph_dir)
        )
    return digits, slots


def text_mask(text, font_path, size, width, height, stroke=0):
    """按目标墨迹框重排一行文字，返回 L 模式 alpha mask。"""
    font = ImageFont.truetype(font_path, size)
    tmp = Image.new(
        "L",
        (max(100, int(size * len(text) * 1.45)), int(size * 2.5)),
        0,
    )
    draw = ImageDraw.Draw(tmp)
    draw.text(
        (30, 20), text, font=font, fill=255,
        stroke_width=stroke, stroke_fill=255,
    )
    bbox = tmp.getbbox()
    if bbox is None:
        raise RuntimeError("文字渲染为空：%s" % text)
    crop = tmp.crop(bbox)
    return crop.resize((width, height), Image.LANCZOS)


def _paste_alpha(img, mask, x, y, width, height, blur, gamma):
    if blur > 0:
        mask = mask.filter(ImageFilter.GaussianBlur(blur))
    alpha = np.power(np.asarray(mask, dtype=np.float32) / 255.0, gamma)
    rgba = np.zeros((height, width, 4), np.uint8)
    rgba[..., :3] = INK_COLOR
    rgba[..., 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    layer = Image.fromarray(rgba, "RGBA")
    img.paste(layer, (x, y), layer)


def paste_text(img, text, x, y, width, height, size, stroke):
    mask = text_mask(text, FONT_PATH, size, width, height, stroke)
    # 正文也走与注册人/地址相同的纸上打印质感：纸纹调制、细颗粒、墨色不匀与轻微吸收边。
    from replace_xu2011_registrant import paste_print_alpha
    paste_print_alpha(
        img, mask, x, y, width, height,
        blur=TEXT_BLUR, gamma=TEXT_GAMMA, opacity=0.96, halo=0.07,
    )


def paste_title(img, text, x, y, width, height):
    """标题中文/括号用同版高清标题字形，标题数字用提取的位图字形。"""
    digits, slots = ensure_title_digits(text)
    mask = Image.open(TITLE_BASE_FILE).convert("L").resize((width, height), Image.LANCZOS)
    # 先清掉底版中的原数字（32），再按写死的槽位贴位图数字。
    arr = np.array(mask)
    cx1, cy1, cx2, cy2 = TITLE_DIGIT_CLEAR
    arr[max(0, cy1 - y):min(height, cy2 - y), max(0, cx1 - x):min(width, cx2 - x)] = 0
    _paste_alpha(img, Image.fromarray(arr, "L"), x, y, width, height, TITLE_BLUR, TITLE_GAMMA)
    for digit, (sx, sy, sw, sh) in zip(digits, slots):
        glyph = Image.open(os.path.join(DIGIT_DIR, digit + ".png")).convert("L")
        glyph = glyph.resize((sw, sh), Image.LANCZOS)
        _paste_alpha(img, glyph, sx, sy, sw, sh, DIGIT_BLUR, DIGIT_GAMMA)


def build_preview(base_path, out_path, ref_path, class_no="33"):
    # 先检查标题底版和数字字形；缺任何东西立即报错，不等清理完纸面再失败。
    title = title_for_class(class_no)
    ensure_title_digits(title)
    if not os.path.exists(TITLE_BASE_FILE):
        raise RuntimeError(
            "标题底版字形缺失：%s；请先运行 tools/extract_xu2011_goods_digits.py。"
            % TITLE_BASE_FILE
        )
    base = Image.open(base_path).convert("RGB")
    clean = clean_old_logo(
        base, CLEAN_REGION, TEXTURE_SOURCE,
        sigma=20.0, feather=20, tex_blur=10.0,
        nx=64, ny=42, iters=6000,
    )
    out = clean.copy()
    paste_title(out, title, *TITLE_BOX)
    for text, x, y, w, h, size, stroke in BODY_BOXES:
        paste_text(out, text, x, y, w, h, size, stroke)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out.save(out_path)
    return base, out


def make_contact_sheet(base, out, ref_path, sheet_path, class_no="33"):
    """参考票面 / 改前 / 改后 三段对比。"""
    ref = Image.open(ref_path).convert("RGB")
    # 参考票面商品区：标题、两行正文及其上下留白。
    ref_crop = ref.crop((48, 750, 1000, 920)).resize((1100, 196), Image.LANCZOS)

    base_crop = base.crop((150, 2240, 2920, 2650))
    out_crop = out.crop((150, 2240, 2920, 2650))
    base_crop = base_crop.resize((1100, round(base_crop.height * 1100 / base_crop.width)), Image.LANCZOS)
    out_crop = out_crop.resize((1100, round(out_crop.height * 1100 / out_crop.width)), Image.LANCZOS)

    label_font = ImageFont.truetype(LABEL_FONT, 24)
    rows = [
        ("参考票面 4570381 商品区", ref_crop),
        ("改前：核定服务项目（第35类）", base_crop),
        ("改后：核定使用商品（第%s类）" % class_no, out_crop),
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
    ap.add_argument("--sheet", default=os.path.join(PREVIEW_DIR, "compare_goods_4570381.png"))
    ap.add_argument("--class-no", default="33", help="标题类别号，支持一位或两位数字")
    args = ap.parse_args()

    base, out = build_preview(args.base, args.out, args.ref, class_no=args.class_no)
    make_contact_sheet(base, out, args.ref, args.sheet, class_no=args.class_no)
    print("saved:", args.out)
    print("class:", args.class_no, "slots:", TITLE_DIGIT_SLOTS[len(str(args.class_no).strip())])
    print("size:", out.size, out.mode)
    print("sheet:", args.sheet)


if __name__ == "__main__":
    main()
