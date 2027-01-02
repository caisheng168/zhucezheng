# -*- coding: utf-8 -*-
"""替换申长雨 2018 版【纸质版】区域9：注册人地址。

只替换“注册人地址”标签右侧的地址正文；左侧标签保留原票像素。地址使用与原票
匹配的宋体 58px、字距 -3.45px（旧地址回放墨迹与票面同为 1234×54px），并按原票
打印质感参数落在固定版位；不碰其他区域。

样本数据来自注册号 76915744 官方记录 assets/cert/shenchangyu_2018_paper/
reg_76915744_old.json 的 appAddr 字段（该字段已按用户确认校正为
“贵州省仁怀市茅台镇迎宾路1号”，覆盖旧库缓存中的错误地址）。
首字“贵”主墨迹相对mask左缘内缩1px，因此槽位 x=558 时主墨迹左缘为559，与注册人“中”对齐。
"""
import argparse
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from replace_xu2011_logo import clean_old_logo
from replace_xu2011_registrant import paste_print_alpha
from replace_shen2018_paper_goods import render_line_mask

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region8.png")
DEFAULT_OUT = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region9.png")
DEFAULT_RECORD = os.path.join(PREVIEW, "reg_76915744_old.json")
FONT_PATH = r"C:\Windows\Fonts\simsun.ttc"

# 原地址墨迹约 (560,2424)-(1794,2478)；清理区四周留 7-8px 安全边。
# 纸纹来源使用上方的完全空白纸带（y2240..2309 内无任何墨点），避免把下方污点带入新纸面。
CLEAN_REGION = (552, 2417, 1802, 2486)
TEXTURE_SOURCE = (552, 2240, 1802, 2309)
ADDR_FONT_SIZE = 58
ADDR_SPACING = -3.45
# 与注册人名称“中”的首字左缘对齐（新地址首字“贵”主墨迹比mask左缘内缩1px，故槽位x=558）；标签“注册人地址”顶部在y=2428。
ADDR_INK_LEFT = 558
ADDR_TOP = 2428
ADDR_INK_COLOR = (16, 17, 15)
ADDR_PRINT = {
    "seed": 20270210,
    "blur": 0.32,
    "gamma": 1.06,
    "opacity": 0.98,
    "halo": 0.025,
    "edge": 0.045,
    "grain_strength": 0.10,
    "noise_strength": 0.03,
    "lowfreq_strength": 0.04,
}
LABEL_KEEP = (180, 2418, 530, 2495)


def load_address(record_path=DEFAULT_RECORD, address_override=None):
    with open(record_path, encoding="utf-8") as fh:
        rec = json.load(fh)
    addr = (address_override or rec.get("appAddr") or "").strip()
    if not addr:
        raise RuntimeError("官方记录缺少注册人地址 appAddr：%s" % record_path)
    return rec, addr


def _ink_bbox(gray, region, threshold=200):
    x0, y0, x1, y1 = region
    mask = gray[y0:y1, x0:x1] < threshold
    ys, xs = np.where(mask)
    if not len(xs):
        raise RuntimeError("检测区内未发现旧地址墨迹：%s" % (region,))
    return [int(x0 + xs.min()), int(y0 + ys.min()),
            int(x0 + xs.max()) + 1, int(y0 + ys.max()) + 1]


def build(base_path=DEFAULT_BASE, out_path=DEFAULT_OUT, record_path=DEFAULT_RECORD,
          address_override=None):
    rec, addr = load_address(record_path, address_override)
    if not os.path.exists(FONT_PATH):
        raise RuntimeError("地址宋体字体不存在：%s" % FONT_PATH)

    base = Image.open(base_path).convert("RGB")
    gray = np.array(base.convert("L"))
    old_bbox = _ink_bbox(gray, CLEAN_REGION, 200)
    x0, y0, x1, y1 = CLEAN_REGION
    if not (old_bbox[0] >= x0 + 2 and old_bbox[1] >= y0 + 2 and
            old_bbox[2] <= x1 - 2 and old_bbox[3] <= y1 - 2):
        raise RuntimeError("旧地址墨迹超出清理区安全边：bbox=%s clean=%s"
                           % (old_bbox, CLEAN_REGION))

    mask, _offx, _offy = render_line_mask(addr, FONT_PATH, ADDR_FONT_SIZE, ADDR_SPACING)
    if ADDR_INK_LEFT + mask.width > 2320:
        raise RuntimeError("注册人地址过长：末端 x=%d，超出本版式右侧安全区"
                           % (ADDR_INK_LEFT + mask.width))

    paper = clean_old_logo(
        base, CLEAN_REGION, TEXTURE_SOURCE,
        sigma=20.0, feather=1, tex_blur=10.0, nx=64, ny=36, iters=5000,
    )
    out = paper.copy()
    paste_print_alpha(
        out, mask, ADDR_INK_LEFT, ADDR_TOP, mask.width, mask.height,
        seed=ADDR_PRINT["seed"], blur=ADDR_PRINT["blur"], gamma=ADDR_PRINT["gamma"],
        opacity=ADDR_PRINT["opacity"], halo=ADDR_PRINT["halo"], edge=ADDR_PRINT["edge"],
        grain_strength=ADDR_PRINT["grain_strength"], noise_strength=ADDR_PRINT["noise_strength"],
        lowfreq_strength=ADDR_PRINT["lowfreq_strength"], ink_color=ADDR_INK_COLOR,
    )
    # 打印质感的墨层限制在原票墨迹框 950×54 内，去掉超出字形框的极弱下缘晕边，
    # 使实际墨迹高度与原地址 54px 一致；框内仍保留完整颗粒、墨色差和边缘质感。
    clipped = paper.copy()
    clipped.paste(
        out.crop((ADDR_INK_LEFT, ADDR_TOP, ADDR_INK_LEFT + mask.width, ADDR_TOP + mask.height)),
        (ADDR_INK_LEFT, ADDR_TOP),
    )
    out = clipped
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out.save(out_path)

    a0 = np.array(base, dtype=np.int16)
    a1 = np.array(out, dtype=np.int16)
    diff = np.max(np.abs(a0 - a1), axis=2) > 0
    allowed = np.zeros(diff.shape, dtype=bool)
    allowed[CLEAN_REGION[1]:CLEAN_REGION[3], CLEAN_REGION[0]:CLEAN_REGION[2]] = True
    allowed[ADDR_TOP:ADDR_TOP + mask.height, ADDR_INK_LEFT:ADDR_INK_LEFT + mask.width] = True
    bad = diff & ~allowed
    if bad.any():
        ys, xs = np.where(bad)
        raise RuntimeError("区域9外出现改动：bbox=(%d,%d,%d,%d)"
                           % (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    lx0, ly0, lx1, ly1 = LABEL_KEEP
    if (a0[ly0:ly1, lx0:lx1] != a1[ly0:ly1, lx0:lx1]).any():
        raise RuntimeError("区域9“注册人地址”标签被误改")
    ys, xs = np.where(diff)
    diff_bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None

    out_gray = np.array(out.convert("L"))
    new_scan = (CLEAN_REGION[0], CLEAN_REGION[1],
                max(CLEAN_REGION[2], ADDR_INK_LEFT + mask.width + 4), CLEAN_REGION[3])
    new_bbox = _ink_bbox(out_gray, new_scan, 200)

    preview = out.copy()
    preview.thumbnail((1280, 1760), Image.LANCZOS)
    preview.save(os.path.join(PREVIEW, "full_region9_preview.jpg"), quality=92)
    box = (150, 2405, 2250, 2510)
    views = [("before: region8 output", base), ("after: region9 rebuilt", out)]
    width = 1320
    row_h = round((box[3] - box[1]) * width / (box[2] - box[0]))
    sheet = Image.new("RGB", (width + 40, len(views) * (row_h + 44) + 10), "white")
    dr = ImageDraw.Draw(sheet)
    lf = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", 24)
    y = 6
    for label, img in views:
        dr.text((12, y), label, font=lf, fill="black")
        y += 34
        crop = img.crop(box).resize((width, row_h), Image.LANCZOS)
        sheet.paste(crop, (20, y))
        y += row_h + 10
    sheet.save(os.path.join(PREVIEW, "compare_address_76915744.png"))

    record = {
        "region_id": 9,
        "reg_no": rec.get("regNum", "76915744"),
        "tm_name": rec.get("tmName", "赖茅"),
        "address": addr,
        "font": FONT_PATH,
        "font_size": ADDR_FONT_SIZE,
        "spacing": ADDR_SPACING,
        "position": [ADDR_INK_LEFT, ADDR_TOP],
        "mask_size": [mask.width, mask.height],
        "old_address_bbox": old_bbox,
        "new_address_bbox": new_bbox,
        "clean_region": list(CLEAN_REGION),
        "texture_source": list(TEXTURE_SOURCE),
        "print_texture": ADDR_PRINT,
        "ink_color": list(ADDR_INK_COLOR),
        "label_keep": list(LABEL_KEEP),
        "diff_bbox": diff_bbox,
        "note": "区域9仅替换注册人地址；“注册人地址”标签和其余区域保持原像素；"
                "地址使用匹配宋体58px/字距-3.45px并加打印质感。首字槽位x=558，主墨迹左缘559与注册人“中”对齐；"
                "顶部由y=2424下移到y=2428，与标签“注册人地址”顶部(2428)上对齐；"
                "地址文本按用户确认的76915744正确地址“贵州省仁怀市茅台镇迎宾路1号”校正。",
    }
    with open(os.path.join(PREVIEW, "address_76915744_provenance.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)
    return out, record, base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--record", default=DEFAULT_RECORD)
    ap.add_argument("--address", default=None)
    args = ap.parse_args()
    out, rec, base = build(args.base, args.out, args.record, args.address)
    print("saved:", args.out, "size:", out.size)
    print("address:", rec["address"])
    print("font:", rec["font"], rec["font_size"], "spacing", rec["spacing"])
    print("mask:", rec["mask_size"], "position:", rec["position"])
    print("old bbox:", rec["old_address_bbox"], "new bbox:", rec["new_address_bbox"])
    print("diff bbox:", rec["diff_bbox"])


if __name__ == "__main__":
    main()
