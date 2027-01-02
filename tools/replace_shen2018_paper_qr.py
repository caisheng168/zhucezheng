# -*- coding: utf-8 -*-
"""替换申长雨 2018 版【纸质版】备用通道的区域14（左下二维码）。

流程：
1. 读取 `qr_area_metrics.json` 固化的原二维码槽位：pos=(215,3082)、size=294×294；
2. 用电子版同一方法生成二维码：`render_qr(QR_URL, 294, "M")`，URL 与电子版一致：
   `QR_HOST_NEW?regNum=76915744&&barCode=<官方fileBarcode>`；
3. 清除旧二维码纸面、在原槽位叠加打印质感墨层；
4. 验证输出尺寸、改动范围、二维码可解码且内容等于目标 URL，保存对照图和整页预览。

本脚本是76915744专用纸质版样张步骤；固定槽位和内容均可追溯到原始测量与官方旧库记录。
"""
import argparse
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from cert_gen import clean_box, paste_textured_mask, render_qr
from cert_from_regno import QR_HOST_NEW

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREVIEW = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
DEFAULT_BASE = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region10.png")
DEFAULT_OUT = os.path.join(ROOT, "assets", "cert", "out_shenchangyu_2018_paper_region14.png")
DEFAULT_RECORD = os.path.join(PREVIEW, "reg_76915744_old.json")
DEFAULT_METRICS = os.path.join(PREVIEW, "qr_area_metrics.json")

# 原二维码测量得到的固定槽位（不可随文字或其它区域移动）
QR_BBOX = (215, 3082, 509, 3376)
QR_POS = (215, 3082)
QR_SIZE = 294
ECC = "M"
# 清除旧二维码的范围：比294×294槽位四周各留6px，避开上方“局长”标签（bottom=3071）。
CLEAN_REGION = (209, 3076, 515, 3382)
INK_COLOR = (22, 23, 21)
PRINT_PARAMS = {
    "seed": 20270214,
    "blur": 0.22,
    "gamma": 0.92,
    "opacity": 0.98,
    "halo": 0.02,
    "edge": 0.035,
    "grain_strength": 0.08,
    "noise_strength": 0.025,
    "lowfreq_strength": 0.025,
}


def load_qr_spec(record_path, metrics_path):
    record = json.loads(open(record_path, encoding="utf-8").read())
    metrics = json.loads(open(metrics_path, encoding="utf-8").read())
    regno = str(record["regNum"]).strip()
    barcode = str(record["fileBarcode"]).strip()
    if not regno or not barcode:
        raise RuntimeError("76915744 旧库记录缺少 regNum/fileBarcode")
    if metrics.get("position") != list(QR_POS) or metrics.get("size") != [QR_SIZE, QR_SIZE]:
        raise RuntimeError("二维码固定槽位与测量文件不一致，请重新确认 qr_area_metrics.json")
    url = "%s?regNum=%s&&barCode=%s" % (QR_HOST_NEW, regno, barcode)
    return record, url


def make_qr_mask(url):
    qm, n, lvl = render_qr(url, QR_SIZE, ECC)
    if qm.size != (QR_SIZE, QR_SIZE):
        raise RuntimeError("二维码渲染尺寸异常：%s" % (qm.size,))
    # render_qr: 黑色模块为0、白色为255；粘贴函数用 alpha=墨迹强度。
    mask = Image.fromarray((255 - np.asarray(qm)).astype(np.uint8), "L")
    return mask, n, lvl


def decode_crop(page):
    """在二维码四周补白边后调 zxingcpp 解码，验证最终墨层可读。"""
    try:
        import zxingcpp
    except Exception as exc:
        return None, "zxingcpp不可用: %s" % exc
    crop = page.crop(QR_BBOX)
    padded = Image.new("RGB", (QR_SIZE + 80, QR_SIZE + 80), "white")
    padded.paste(crop, (40, 40))
    result = zxingcpp.read_barcode(np.array(padded.convert("RGB")))
    if result is None:
        return None, "decode failed"
    return result.text, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--record", default=DEFAULT_RECORD)
    ap.add_argument("--metrics", default=DEFAULT_METRICS)
    args = ap.parse_args()

    record, url = load_qr_spec(args.record, args.metrics)
    mask, modules, lvl = make_qr_mask(url)

    base = Image.open(args.base).convert("RGB")
    if base.size != (2480, 3507):
        raise RuntimeError("底图尺寸异常：%s" % (base.size,))
    # 清掉旧二维码，保留槽位周围纸面；二维码墨层在下面单独用打印质感叠加。
    out = clean_box(base, CLEAN_REGION, pad=0, feather=2, row_thr=200, noise_sigma=0.8)
    paste_textured_mask(
        out, mask, QR_POS[0], QR_POS[1], INK_COLOR,
        seed=PRINT_PARAMS["seed"], blur=PRINT_PARAMS["blur"], gamma=PRINT_PARAMS["gamma"],
        opacity=PRINT_PARAMS["opacity"], halo=PRINT_PARAMS["halo"], edge=PRINT_PARAMS["edge"],
        grain_strength=PRINT_PARAMS["grain_strength"], noise_strength=PRINT_PARAMS["noise_strength"],
        lowfreq_strength=PRINT_PARAMS["lowfreq_strength"],
    )
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    out.save(args.out)

    a0 = np.asarray(base, dtype=np.int16)
    a1 = np.asarray(out, dtype=np.int16)
    changed = np.max(np.abs(a0 - a1), axis=2) > 0
    allowed = np.zeros(changed.shape, dtype=bool)
    x0, y0, x1, y1 = CLEAN_REGION
    allowed[y0:y1, x0:x1] = True
    bad = changed & ~allowed
    if bad.any():
        ys, xs = np.where(bad)
        raise RuntimeError("二维码区域外出现改动：bbox=(%d,%d,%d,%d)" %
                           (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    ys, xs = np.where(changed)
    diff_bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]

    decoded, error = decode_crop(out)
    if decoded != url:
        raise RuntimeError("二维码解码验证失败：%r；期望 %r" % (decoded, url))

    preview = out.copy()
    preview.thumbnail((1280, 1760), Image.LANCZOS)
    preview.save(os.path.join(PREVIEW, "full_region14_preview.jpg"), quality=92)

    # 二维码位置对照：左右并排原二维码与新二维码同一裁剪框。
    box = (150, 3000, 650, 3430)
    sheet = Image.new("RGB", (1070, 500), "white")
    dr = ImageDraw.Draw(sheet)
    lf = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", 20)
    for i, (label, img) in enumerate(
            [("before: original QR (32261326)", base),
             ("after: QR 76915744, print texture", out)]):
        x = 10 + i * 530
        dr.text((x + 4, 8), label, font=lf, fill="black")
        crop = img.crop(box).resize((500, 430), Image.LANCZOS)
        sheet.paste(crop, (x, 46))
    sheet.save(os.path.join(PREVIEW, "compare_qr_76915744.png"))

    prov = {
        "region_id": 14,
        "reg_no": str(record["regNum"]),
        "file_barcode": str(record["fileBarcode"]),
        "qr_url": url,
        "qr_slot": {"bbox": list(QR_BBOX), "position": list(QR_POS),
                    "size": [QR_SIZE, QR_SIZE], "ecc": ECC},
        "modules": modules,
        "module_pitch": QR_SIZE / float(modules),
        "modules_ecl_level": lvl,
        "qr_print_texture": PRINT_PARAMS,
        "ink_color": list(INK_COLOR),
        "clean_region": list(CLEAN_REGION),
        "diff_bbox": diff_bbox,
        "decoded": decoded,
        "source_metrics": os.path.relpath(args.metrics, ROOT).replace("\\", "/"),
        "note": "固定槽位取自原二维码区域；内容和URL方法沿用电子版。",
    }
    with open(os.path.join(PREVIEW, "qr_76915744_provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(prov, fh, ensure_ascii=False, indent=2)

    print("saved:", args.out, "size:", out.size)
    print("qr modules:", modules, "pitch:", QR_SIZE / float(modules), "ecc:", lvl)
    print("qr slot:", QR_BBOX, "diff bbox:", diff_bbox)
    print("decoded OK:", decoded)


if __name__ == "__main__":
    main()
