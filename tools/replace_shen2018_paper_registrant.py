# -*- coding: utf-8 -*-
"""替换申长雨 2018 版【纸质版】区域8：注册人名称。

只替换“注 册 人”标签右侧的名称；左侧“注 册 人”保留原票像素。名称使用原票匹配
的宋体 58px、字距 -3.7px（旧名称测试墨迹与票面同为 696×54px），并按原票打印质感
参数落在固定版位；不碰其他区域。

样本数据来自注册号 76915744 官方记录 assets/cert/shenchangyu_2018_paper/
reg_76915744_old.json 的 appPerson 字段。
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
DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region7.png")
DEFAULT_OUT = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region8.png")
DEFAULT_RECORD = os.path.join(PREVIEW, "reg_76915744_old.json")
FONT_PATH = r"C:\Windows\Fonts\simsun.ttc"

# 原名称墨迹范围约 (559,2165)-(1255,2219)；清理区四周留 7-20px 安全边，
# 纸纹来源使用正下方同尺寸空白纸带。
CLEAN_REGION = (545, 2158, 1275, 2230)
TEXTURE_SOURCE = (545, 2245, 1275, 2317)
NAME_FONT_SIZE = 58
NAME_SPACING = -3.7
NAME_INK_LEFT = 559
# 标签“注 册 人”墨迹顶部在 y=2168；名称下移3px与标签上对齐。
NAME_TOP = 2168
NAME_INK_COLOR = (8, 9, 8)
NAME_PRINT = {
    "seed": 20270209,
    "blur": 0.42,
    "gamma": 1.08,
    "opacity": 0.98,
    "halo": 0.045,
    "edge": 0.055,
    "grain_strength": 0.10,
    "noise_strength": 0.03,
    "lowfreq_strength": 0.04,
}
LABEL_KEEP = (180, 2160, 525, 2235)


def load_registrant(record_path=DEFAULT_RECORD, name_override=None):
    with open(record_path, encoding="utf-8") as fh:
        rec = json.load(fh)
    name = (name_override or rec.get("appPerson") or "").strip()
    if not name:
        raise RuntimeError("官方记录缺少注册人名称 appPerson：%s" % record_path)
    return rec, name


def _ink_bbox(gray, region, threshold=200):
    x0, y0, x1, y1 = region
    mask = gray[y0:y1, x0:x1] < threshold
    ys, xs = np.where(mask)
    if not len(xs):
        raise RuntimeError("清理区内未检测到旧名称墨迹：%s" % (region,))
    return [int(x0 + xs.min()), int(y0 + ys.min()),
            int(x0 + xs.max()) + 1, int(y0 + ys.max()) + 1]


def build(base_path=DEFAULT_BASE, out_path=DEFAULT_OUT, record_path=DEFAULT_RECORD,
          name_override=None):
    rec, name = load_registrant(record_path, name_override)
    if not os.path.exists(FONT_PATH):
        raise RuntimeError("注册人宋体字体不存在：%s" % FONT_PATH)

    base = Image.open(base_path).convert("RGB")
    gray = np.array(base.convert("L"))
    old_bbox = _ink_bbox(gray, CLEAN_REGION, 200)
    # 旧墨迹必须完整落在清理区内侧至少 2px，配合 feather=1 才能彻底去干净。
    x0, y0, x1, y1 = CLEAN_REGION
    if not (old_bbox[0] >= x0 + 2 and old_bbox[1] >= y0 + 2 and
            old_bbox[2] <= x1 - 2 and old_bbox[3] <= y1 - 2):
        raise RuntimeError("旧注册人墨迹超出清理区安全边：bbox=%s clean=%s"
                           % (old_bbox, CLEAN_REGION))

    mask, _offx, _offy = render_line_mask(name, FONT_PATH, NAME_FONT_SIZE, NAME_SPACING)
    # 新名称可以按原票版位向右延伸，但不能越过右侧内边框前的文字安全区。
    if NAME_INK_LEFT + mask.width > 2320:
        raise RuntimeError("注册人名称过长：末端 x=%d，超出本版式右侧安全区"
                           % (NAME_INK_LEFT + mask.width))

    out = clean_old_logo(
        base, CLEAN_REGION, TEXTURE_SOURCE,
        sigma=20.0, feather=1, tex_blur=10.0, nx=64, ny=36, iters=5000,
    )
    paste_print_alpha(
        out, mask, NAME_INK_LEFT, NAME_TOP, mask.width, mask.height,
        seed=NAME_PRINT["seed"], blur=NAME_PRINT["blur"], gamma=NAME_PRINT["gamma"],
        opacity=NAME_PRINT["opacity"], halo=NAME_PRINT["halo"], edge=NAME_PRINT["edge"],
        grain_strength=NAME_PRINT["grain_strength"], noise_strength=NAME_PRINT["noise_strength"],
        lowfreq_strength=NAME_PRINT["lowfreq_strength"], ink_color=NAME_INK_COLOR,
    )
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out.save(out_path)

    a0 = np.array(base, dtype=np.int16)
    a1 = np.array(out, dtype=np.int16)
    diff = np.max(np.abs(a0 - a1), axis=2) > 0
    allowed = np.zeros(diff.shape, dtype=bool)
    allowed[CLEAN_REGION[1]:CLEAN_REGION[3], CLEAN_REGION[0]:CLEAN_REGION[2]] = True
    # 新名称比旧名称长，允许在右侧空白版面内延伸到新字形范围。
    allowed[NAME_TOP:NAME_TOP + mask.height, NAME_INK_LEFT:NAME_INK_LEFT + mask.width] = True
    bad = diff & ~allowed
    if bad.any():
        ys, xs = np.where(bad)
        raise RuntimeError("区域8外出现改动：bbox=(%d,%d,%d,%d)"
                           % (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    lx0, ly0, lx1, ly1 = LABEL_KEEP
    if (a0[ly0:ly1, lx0:lx1] != a1[ly0:ly1, lx0:lx1]).any():
        raise RuntimeError("区域8“注 册 人”标签被误改")
    ys, xs = np.where(diff)
    diff_bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None

    # 输出名称实际墨迹范围（阈值 200）
    out_gray = np.array(out.convert("L"))
    new_scan = (CLEAN_REGION[0], CLEAN_REGION[1],
                max(CLEAN_REGION[2], NAME_INK_LEFT + mask.width + 4), CLEAN_REGION[3])
    new_bbox = _ink_bbox(out_gray, new_scan, 200)

    # 对照图与整页预览
    preview = out.copy()
    preview.thumbnail((1280, 1760), Image.LANCZOS)
    preview.save(os.path.join(PREVIEW, "full_region8_preview.jpg"), quality=92)
    box = (150, 2145, 1950, 2255)
    views = [("before: region7 output", base), ("after: region8 rebuilt", out)]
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
    sheet.save(os.path.join(PREVIEW, "compare_registrant_76915744.png"))

    record = {
        "region_id": 8,
        "reg_no": rec.get("regNum", "76915744"),
        "tm_name": rec.get("tmName", "赖茅"),
        "registrant_name": name,
        "font": FONT_PATH,
        "font_size": NAME_FONT_SIZE,
        "spacing": NAME_SPACING,
        "position": [NAME_INK_LEFT, NAME_TOP],
        "mask_size": [mask.width, mask.height],
        "old_name_bbox": old_bbox,
        "new_name_bbox": new_bbox,
        "clean_region": list(CLEAN_REGION),
        "texture_source": list(TEXTURE_SOURCE),
        "print_texture": NAME_PRINT,
        "ink_color": list(NAME_INK_COLOR),
        "label_keep": list(LABEL_KEEP),
        "diff_bbox": diff_bbox,
        "note": "区域8仅替换注册人名称；“注 册 人”标签和其余区域保持原像素；"
                "名称使用匹配宋体58px/字距-3.7px并加打印质感；旧名称测试墨迹与票面同为696×54px。"
                "顶部由y=2165下移到y=2168，使名称与标签“注 册 人”顶部(2168)对齐。",
    }
    with open(os.path.join(PREVIEW, "registrant_76915744_provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)
    return out, record, base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--record", default=DEFAULT_RECORD)
    ap.add_argument("--name", default=None)
    args = ap.parse_args()
    out, rec, base = build(args.base, args.out, args.record, args.name)
    print("saved:", args.out, "size:", out.size)
    print("registrant:", rec["registrant_name"])
    print("font:", rec["font"], rec["font_size"], "spacing", rec["spacing"])
    print("mask:", rec["mask_size"], "position:", rec["position"])
    print("old bbox:", rec["old_name_bbox"], "new bbox:", rec["new_name_bbox"])
    print("diff bbox:", rec["diff_bbox"])


if __name__ == "__main__":
    main()
