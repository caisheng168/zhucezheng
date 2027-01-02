# -*- coding: utf-8 -*-
"""替换申长雨 2018 版【纸质版】区域10：注册日期与有效期数字。

只替换“注册日期 2019年06月07日 有效期至 2029年06月06日”中的数字，
“注册日期”“有效期至”标签和“年月日”分隔字保持原票像素；数字使用
`glyphs_date` 中从纸质票面日期行提取的西文衬线位图（不使用系统字体），
按原票固定槽位居中并叠加打印质感。

样本数据为注册号 76915744：注册日期 2024-09-07，有效期至 2034-09-06。
当前纸质参考票日期没有数字 5；目标日期所需 0/2/3/4/6/7/9 齐备，缺字直接报错。
"""
import argparse
import datetime as dt
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from replace_xu2011_logo import clean_old_logo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region9.png")
DEFAULT_OUT = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region10.png")
DEFAULT_RECORD = os.path.join(PREVIEW, "reg_76915744_old.json")
GLYPH_DIR = os.path.join(PREVIEW, "glyphs_date")

# 日期数字清理框：避开“年”“月”“日”和标签，只覆盖旧的8位日期数字。
CLEAN_BOXES = [
    ("reg_year", (556, 2852, 665, 2902)),
    ("reg_month", (718, 2852, 776, 2902)),
    ("reg_day", (825, 2852, 883, 2902)),
    ("valid_year", (1331, 2850, 1439, 2899)),
    ("valid_month", (1491, 2850, 1549, 2899)),
    ("valid_day", (1598, 2850, 1656, 2899)),
]
TEXTURE_SOURCE = (552, 2240, 1802, 2309)

# 槽位中心来自票面旧日期数字的实际中心（列坐标）；每组依次为年4位、月2位、日2位。
FIELD_SLOTS = [
    {
        "name": "reg",
        "year_centers": [571.5, 599.0, 625.5, 652.5],
        "month_centers": [732.5, 759.5],
        "day_centers": [840.5, 865.5],
        "top": 2859,
    },
    {
        "name": "valid",
        "year_centers": [1346.0, 1373.5, 1399.0, 1426.0],
        "month_centers": [1506.5, 1533.5],
        "day_centers": [1613.5, 1640.0],
        "top": 2857,
    },
]
DATE_PRINT = {
    "seed": 20270211,
    "blur": 0.16,
    "gamma": 0.98,
    "opacity": 0.97,
    "halo": 0.018,
    "edge": 0.035,
    "grain_strength": 0.10,
    "noise_strength": 0.03,
    "lowfreq_strength": 0.04,
}
INK_COLOR = (18, 19, 17)
KEEP_BOXES = {
    "reg_year_sep": (666, 2840, 718, 2910),
    "reg_month_sep": (780, 2840, 818, 2910),
    "reg_day_sep": (890, 2840, 924, 2910),
    "valid_year_sep": (1440, 2840, 1491, 2900),
    "valid_month_sep": (1553, 2840, 1592, 2900),
    "valid_day_sep": (1664, 2840, 1698, 2900),
    "labels": (180, 2835, 535, 2930),
}


def load_dates(record_path=DEFAULT_RECORD):
    with open(record_path, encoding="utf-8") as fh:
        rec = json.load(fh)
    reg = (rec.get("regDate") or "").strip()
    valid = (rec.get("endDate") or "").strip()
    if not reg or not valid:
        raise RuntimeError("记录缺少 regDate/endDate：%s" % record_path)
    try:
        reg_d = dt.datetime.strptime(reg, "%Y-%m-%d").date()
        valid_d = dt.datetime.strptime(valid, "%Y-%m-%d").date()
    except ValueError as exc:
        raise RuntimeError("日期字段格式错误：regDate=%r endDate=%r" % (reg, valid)) from exc
    return rec, reg_d, valid_d


def _load_glyphs(text):
    glyphs = {}
    missing = []
    for ch in text:
        path = os.path.join(GLYPH_DIR, ch + ".png")
        if not os.path.exists(path):
            missing.append(ch)
        else:
            glyphs[ch] = Image.open(path).convert("L")
    if missing:
        raise RuntimeError(
            "日期位图字形缺失：%s；请补含对应数字的2018版纸质参考票后运行 "
            "tools/extract_shen2018_paper_date_glyphs.py（不用系统字体补齐）。"
            % "".join(sorted(set(missing)))
        )
    return glyphs


def _bbox(gray, region, threshold=200):
    x0, y0, x1, y1 = region
    mask = gray[y0:y1, x0:x1] < threshold
    ys, xs = np.where(mask)
    if not len(xs):
        raise RuntimeError("检测区未发现墨迹：%r" % (region,))
    return [int(x0 + xs.min()), int(y0 + ys.min()),
            int(x0 + xs.max()) + 1, int(y0 + ys.max()) + 1]


def _paste_digit_with_texture(img, mask, center_x, top, seed):
    x = int(round(center_x - mask.width / 2.0))
    from replace_xu2011_registrant import paste_print_alpha
    paste_print_alpha(
        img, mask, x, top, mask.width, mask.height,
        seed=seed, blur=DATE_PRINT["blur"], gamma=DATE_PRINT["gamma"],
        opacity=DATE_PRINT["opacity"], halo=DATE_PRINT["halo"], edge=DATE_PRINT["edge"],
        grain_strength=DATE_PRINT["grain_strength"], noise_strength=DATE_PRINT["noise_strength"],
        lowfreq_strength=DATE_PRINT["lowfreq_strength"], ink_color=INK_COLOR,
    )
    return [x, top, mask.width, mask.height]


def build(base_path=DEFAULT_BASE, out_path=DEFAULT_OUT, record_path=DEFAULT_RECORD):
    rec, reg_d, valid_d = load_dates(record_path)
    fields = [reg_d.strftime("%Y%m%d"), valid_d.strftime("%Y%m%d")]
    glyphs = _load_glyphs("".join(fields) + "012346789")
    if len(fields[0]) != 8 or len(fields[1]) != 8:
        raise RuntimeError("日期必须为8位数字：%r" % (fields,))

    base = Image.open(base_path).convert("RGB")
    gray = np.array(base.convert("L"))
    old_boxes = {}
    for name, box in CLEAN_BOXES:
        old_boxes[name] = _bbox(gray, box, 200)

    out = base.copy()
    for name, box in CLEAN_BOXES:
        bx0, by0, bx1, by1 = box
        bw, bh = bx1 - bx0, by1 - by0
        texture = (TEXTURE_SOURCE[0], TEXTURE_SOURCE[1],
                   TEXTURE_SOURCE[0] + bw, TEXTURE_SOURCE[1] + bh)
        out = clean_old_logo(
            out, box, texture,
            sigma=12.0, feather=1, tex_blur=6.0, nx=24, ny=18, iters=2500,
        )

    placements = []
    seed_idx = 0
    for field_index, (field, text) in enumerate(zip(FIELD_SLOTS, fields)):
        parts = [text[:4], text[4:6], text[6:8]]
        groups = [
            (FIELD_SLOTS[field_index]["year_centers"], parts[0]),
            (FIELD_SLOTS[field_index]["month_centers"], parts[1]),
            (FIELD_SLOTS[field_index]["day_centers"], parts[2]),
        ]
        for centers, group in groups:
            if len(centers) != len(group):
                raise RuntimeError("日期槽位数量不匹配：%s/%s" % (centers, group))
            for ch, center in zip(group, centers):
                seed_idx += 1
                rect = _paste_digit_with_texture(
                    out, glyphs[ch], center, FIELD_SLOTS[field_index]["top"],
                    DATE_PRINT["seed"] + seed_idx * 13,
                )
                placements.append({
                    "field": field,
                    "digit": ch,
                    "center_x": center,
                    "rect": rect,
                    "seed": DATE_PRINT["seed"] + seed_idx * 13,
                })

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out.save(out_path)

    a0 = np.array(base, dtype=np.int16)
    a1 = np.array(out, dtype=np.int16)
    diff = np.max(np.abs(a0 - a1), axis=2) > 0
    allowed = np.zeros(diff.shape, dtype=bool)
    for _name, (x0, y0, x1, y1) in CLEAN_BOXES:
        allowed[y0:y1, x0:x1] = True
    bad = diff & ~allowed
    if bad.any():
        ys, xs = np.where(bad)
        raise RuntimeError("区域10外出现改动：bbox=(%d,%d,%d,%d)"
                           % (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    for name, (x0, y0, x1, y1) in KEEP_BOXES.items():
        if (a0[y0:y1, x0:x1] != a1[y0:y1, x0:x1]).any():
            raise RuntimeError("区域10保留项被误改：%s" % name)
    ys, xs = np.where(diff)
    diff_bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None

    out_gray = np.array(out.convert("L"))
    new_boxes = {}
    for name, box in CLEAN_BOXES:
        new_boxes[name] = _bbox(out_gray, box, 200)

    preview = out.copy()
    preview.thumbnail((1280, 1760), Image.LANCZOS)
    preview.save(os.path.join(PREVIEW, "full_region10_preview.jpg"), quality=92)
    crop_box = (170, 2800, 1800, 2960)
    views = [("before: region9 output", base), ("after: region10 rebuilt", out)]
    width = 1360
    row_h = round((crop_box[3] - crop_box[1]) * width / (crop_box[2] - crop_box[0]))
    sheet = Image.new("RGB", (width + 40, len(views) * (row_h + 44) + 10), "white")
    dr = ImageDraw.Draw(sheet)
    lf = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", 24)
    y = 6
    for label, img in views:
        dr.text((12, y), label, font=lf, fill="black")
        y += 34
        sheet.paste(img.crop(crop_box).resize((width, row_h), Image.LANCZOS), (20, y))
        y += row_h + 10
    sheet.save(os.path.join(PREVIEW, "compare_dates_76915744.png"))

    record = {
        "region_id": 10,
        "reg_no": rec.get("regNum", "76915744"),
        "tm_name": rec.get("tmName", "赖茅"),
        "reg_date": reg_d.isoformat(),
        "valid_until": valid_d.isoformat(),
        "date_text": ["%s年%s月%s日" % (f[:4], f[4:6], f[6:8]) for f in fields],
        "glyph_dir": "glyphs_date",
        "glyph_files": {ch: ch + ".png" for ch in "012346789"},
        "date_digit_height": 36,
        "date_slot_top": [f["top"] for f in FIELD_SLOTS],
        "date_placements": placements,
        "clean_boxes": [list(b) for _n, b in CLEAN_BOXES],
        "texture_source": list(TEXTURE_SOURCE),
        "print_texture": DATE_PRINT,
        "ink_color": list(INK_COLOR),
        "old_digit_bboxes": old_boxes,
        "new_digit_bboxes": new_boxes,
        "diff_bbox": diff_bbox,
        "note": "区域10仅替换两个日期数字，保留注册日期/有效期至标签与年月日分隔字；"
                "数字为2018纸质票面提取的西文衬线位图（05提供0/1/2/6/7/9，03提供4/3，01提供8），"
                "统一36px高，按旧票槽位居中并叠加打印质感；当前参考无数字5，目标日期不使用5。",
    }
    with open(os.path.join(PREVIEW, "date_76915744_provenance.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)
    return out, record, base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--record", default=DEFAULT_RECORD)
    args = ap.parse_args()
    out, rec, base = build(args.base, args.out, args.record)
    print("saved:", args.out, "size:", out.size)
    print("reg_date:", rec["reg_date"], "valid_until:", rec["valid_until"])
    print("date_text:", " | ".join(rec["date_text"]))
    print("old_boxes:", rec["old_digit_bboxes"])
    print("new_boxes:", rec["new_digit_bboxes"])
    print("diff_bbox:", rec["diff_bbox"])


if __name__ == "__main__":
    main()
