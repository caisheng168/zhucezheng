# -*- coding: utf-8 -*-
"""为申长雨2018版【纸质版】模板按注册号生成完整证书。

该入口现为申长雨 V5.1 注册证的默认整证通道，由 `cert_from_regno.py` 自动调用；
电子版 `cert/42500948.json` 保留为备选（`--electronic`）。
本脚本串联已验证的9个可变区域：区域1条码/编码文字、区域3注册号、区域5图样、
区域6分类标题数字、区域7商品前缀与正文、区域8注册人、区域9地址、区域10日期、
区域14二维码。固定区域（国徽/标题/局长/签名/发证机关/红章/边框页码）保持模板像素。
地址支持 `--address` 覆盖；中国贵州茅台酒厂（集团）有限责任公司默认采用用户确认的
“贵州省仁怀市茅台镇迎宾路1号”，防止旧库缓存地址误入整证。

样本管线脚本仍保留固定样本预览输出；本脚本运行期间会原子备份/恢复这些样本预览，
避免生成新注册号时覆盖76915744的对照图与provenance。
"""
import argparse
import contextlib
import copy
import json
import os
import re
import shutil
import subprocess
import sys

import numpy as np
import zxingcpp
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import cert_gen
from cert_from_regno import fetch_old, pick_old, resolve_logo

PREVIEW = os.path.join(ROOT, "assets", "cert", "shenchangyu_2018_paper")
CONFIG = os.path.join(ROOT, "cert", "shenchangyu_2018_paper.json")
TEMPLATE = os.path.join(PREVIEW, "template.jpg")
METRICS = os.path.join(PREVIEW, "qr_area_metrics.json")

SAMPLE_PREVIEW_FILES = [
    "full_region5_preview.jpg", "compare_logo_76915744.png", "logo_76915744_provenance.json",
    "full_region7_preview.jpg", "compare_goods_76915744.png", "goods_76915744_provenance.json",
    "full_region8_preview.jpg", "compare_registrant_76915744.png", "registrant_76915744_provenance.json",
    "full_region9_preview.jpg", "compare_address_76915744.png", "address_76915744_provenance.json",
    "full_region10_preview.jpg", "compare_dates_76915744.png", "date_76915744_provenance.json",
    "full_region14_preview.jpg", "compare_qr_76915744.png", "qr_76915744_provenance.json",
]


@contextlib.contextmanager
def protect_sample_previews():
    saved = {}
    for name in SAMPLE_PREVIEW_FILES:
        path = os.path.join(PREVIEW, name)
        saved[path] = open(path, "rb").read() if os.path.exists(path) else None
    try:
        yield
    finally:
        for path, data in saved.items():
            if data is None:
                if os.path.exists(path):
                    os.remove(path)
            else:
                with open(path, "wb") as fh:
                    fh.write(data)


def run_stage(script, *args):
    cmd = [sys.executable, os.path.join(ROOT, "tools", script), *map(str, args)]
    proc = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError("阶段失败: %s\nSTDOUT:\n%s\nSTDERR:\n%s" % (
            " ".join(cmd), proc.stdout[-2000:], proc.stderr[-2000:]))
    return proc.stdout


def _load_or_fetch_record(regno, record_path=None):
    if record_path:
        rec = json.load(open(record_path, encoding="utf-8"))
        path = record_path
    else:
        default_path = os.path.join(PREVIEW, "reg_%s_old.json" % regno)
        if os.path.exists(default_path):
            rec = json.load(open(default_path, encoding="utf-8"))
            path = default_path
        else:
            rows = fetch_old(regno)
            rec = pick_old(rows)
            if not rec:
                raise RuntimeError("官方旧库未查到注册号 %s" % regno)
            path = default_path
            os.makedirs(PREVIEW, exist_ok=True)
            json.dump(rec, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return rec, path


def _prepare_logo(regno, rec, logo_path=None):
    if logo_path:
        return logo_path
    default_logo = os.path.join(PREVIEW, "logo_%s.jpg" % regno)
    if os.path.exists(default_logo):
        return default_logo
    src = resolve_logo(regno, rec.get("imageUrl") or rec.get("tmUrl") or "")
    if not src:
        raise RuntimeError("注册号 %s 官方图样下载失败" % regno)
    shutil.copy2(src, default_logo)
    return default_logo


def _decode_texts(img):
    results = zxingcpp.read_barcodes(np.array(img.convert("RGB")))
    return [r.text for r in results if getattr(r, "text", None)]


def build_full(regno, record_path=None, logo_path=None, address_override=None,
               out_path=None, preview_path=None, compare_path=None, provenance_path=None,
               logo_max_height=760, address_label=None):
    regno = str(regno).strip()
    if not (regno.isdigit() and len(regno) == 8):
        raise RuntimeError("注册号应为8位数字: %r" % regno)
    rec, record_path = _load_or_fetch_record(regno, record_path)
    cls = str(rec.get("intCls") or rec.get("intlCls") or "").strip()
    cls_match = re.search(r"\d+", cls)
    if not cls_match:
        raise RuntimeError("官方记录缺少分类号: %s" % record_path)
    cls = cls_match.group(0)
    holder = (rec.get("appPerson") or rec.get("applyCnName") or "").strip()
    # 旧库缓存中该公司的地址是旧地址；用户已确认现用正确地址，默认整证生成统一采用确认值。
    address_correction = {
        "中国贵州茅台酒厂（集团）有限责任公司": "贵州省仁怀市茅台镇迎宾路1号",
    }.get(holder)
    effective_address_override = address_override or address_correction
    address = (effective_address_override or rec.get("applyCnAddr") or rec.get("appAddr") or "").strip()
    if not holder or not address:
        raise RuntimeError("官方记录缺少注册人或地址")
    barcode = (rec.get("fileBarcode") or "").strip()
    if not barcode:
        raise RuntimeError("官方记录缺少 fileBarcode")
    effect = (rec.get("effectInfo") or "").strip().strip("*")
    if not effect:
        raise RuntimeError("官方记录缺少 effectInfo（左上方编码文字或查询接口未返回）")
    code_text = "*%s*" % effect

    logo_path = _prepare_logo(regno, rec, logo_path)
    os.makedirs(PREVIEW, exist_ok=True)
    out_path = out_path or os.path.join(PREVIEW, "full_%s.png" % regno)
    preview_path = preview_path or os.path.join(PREVIEW, "full_%s_preview.jpg" % regno)
    compare_path = compare_path or os.path.join(PREVIEW, "compare_%s_full.png" % regno)
    provenance_path = provenance_path or os.path.join(PREVIEW, "full_%s_provenance.json" % regno)

    work = os.path.join(PREVIEW, "_work_%s" % regno)
    os.makedirs(work, exist_ok=True)
    stage3 = os.path.join(work, "stage_region3.png")
    stage5 = os.path.join(work, "stage_region5.png")
    stage6 = os.path.join(work, "stage_region6.png")
    stage7 = os.path.join(work, "stage_region7.png")
    stage8 = os.path.join(work, "stage_region8.png")
    stage9 = os.path.join(work, "stage_region9.png")
    stage10 = os.path.join(work, "stage_region10.png")
    stage14 = os.path.join(work, "stage_region14.png")

    with protect_sample_previews():
        # 区域1+3：左上PDF417/编码文字 + 右上注册号。
        cfg = json.load(open(CONFIG, encoding="utf-8"))
        cfg["fields"] = [f for f in cfg["fields"] if f["key"] in ("pdf417", "code_text", "reg_no")]
        cfg["data"] = {
            "reg_no": regno,
            "pdf417": barcode,
            "code_text": code_text,
            "print_code_date": str(rec.get("printDate") or "").replace("-", "")[2:],
        }
        cfg["output"] = stage3
        cert_gen.build(copy.deepcopy(cfg), stage3)

        # 区域5：官方图样。对于纵向图样用最大高度限制，保持比例并上下留白。
        run_stage("replace_shen2018_paper_logo.py", "--base", stage3, "--logo", logo_path,
                  "--meta", os.path.join(PREVIEW, "logo_%s.json" % regno),
                  "--out", stage5, "--max-height", logo_max_height)

        # 区域6：标题里的国际分类数字（保留中文、冒号、右括号）。
        import replace_shen2018_paper_class as cls_mod
        base5 = Image.open(stage5).convert("RGB")
        out6, placements, digits = cls_mod.replace_class(base5, cls)
        if digits != cls:
            raise RuntimeError("分类标题渲染异常")
        out6.save(stage6)

        # 区域7：前缀数字 + 官方商品正文。
        import replace_shen2018_paper_goods as goods_mod
        goods_mod.build(stage6, stage7, record_path, cls)

        # 区域8/9：注册人和地址。
        import replace_shen2018_paper_registrant as reg_mod
        reg_mod.build(stage7, stage8, record_path)

        import replace_shen2018_paper_address as addr_mod
        addr_mod.build(stage8, stage9, record_path, address_override=address)

        # 区域10：注册日期和有效期数字。
        import replace_shen2018_paper_dates as dates_mod
        dates_mod.build(stage9, stage10, record_path)

        # 区域14：固定槽位二维码（沿用电子版的barCode/URL规则）。
        run_stage("replace_shen2018_paper_qr.py", "--base", stage10, "--out", stage14,
                  "--record", record_path, "--metrics", METRICS)

    final = Image.open(stage14).convert("RGB")
    if final.size != (2480, 3507):
        raise RuntimeError("生成尺寸异常: %s" % (final.size,))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    final.save(out_path, compress_level=6)

    # 整页预览、原模板对照与派生信息。
    prev = final.copy()
    prev.thumbnail((1280, 1760), Image.LANCZOS)
    prev.save(preview_path, quality=92)
    orig = Image.open(TEMPLATE).convert("RGB")
    box_w, box_h = 560, 792
    sheet = Image.new("RGB", (box_w * 2 + 60, box_h + 82), "white")
    dr = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", 22)
    dr.text((18, 8), "before: paper template", font=font, fill="black")
    dr.text((box_w + 42, 8), "after: full %s" % regno, font=font, fill="black")
    sheet.paste(orig.resize((box_w, box_h), Image.LANCZOS), (15, 44))
    sheet.paste(final.resize((box_w, box_h), Image.LANCZOS), (box_w + 45, 44))
    sheet.save(compare_path)

    qr_url = "https://pub.sbj.cnipa.gov.cn/toas-pub-prod/portalui-pub-prod/registerNoticeMobile?regNum=%s&&barCode=%s" % (regno, barcode)
    texts = _decode_texts(final)
    if barcode not in texts or qr_url not in texts:
        # 整页识别偶尔漏掉小码，按区域裁片二次确认并保留整页结果。
        print("full-page decode:", texts)
        crop1 = final.crop((190, 390, 830, 540))
        crop14 = final.crop((190, 3050, 540, 3400))
        texts = _decode_texts(crop1) + _decode_texts(crop14)
    if barcode not in texts:
        raise RuntimeError("PDF417解码校验失败: %s" % texts)
    if qr_url not in texts:
        raise RuntimeError("二维码解码校验失败: %s" % texts)

    meta = {
        "reg_no": regno,
        "tm_name": rec.get("tmName"),
        "class_no": int(cls),
        "reg_date": rec.get("regDate"),
        "end_date": rec.get("endDate"),
        "print_date": rec.get("printDate"),
        "holder": holder,
        "address": address,
        "official_record_address": rec.get("appAddr"),
        "address_override": effective_address_override,
        "file_barcode": barcode,
        "code_text": code_text,
        "goods_raw": rec.get("goods", "").strip(),
        "logo_file": os.path.relpath(logo_path, ROOT).replace("\\", "/"),
        "record_file": os.path.relpath(record_path, ROOT).replace("\\", "/"),
        "template": os.path.relpath(TEMPLATE, ROOT).replace("\\", "/"),
        "out_file": os.path.relpath(out_path, ROOT).replace("\\", "/"),
        "preview_file": os.path.relpath(preview_path, ROOT).replace("\\", "/"),
        "compare_file": os.path.relpath(compare_path, ROOT).replace("\\", "/"),
        "size": list(final.size),
        "logo_target": {"max_height": int(logo_max_height), "center": [1250, 1323]},
        "regions": {"done": [1, 3, 5, 6, 7, 8, 9, 10, 14],
                     "fixed": [2, 4, 11, 12, 13, 15, 16]},
        "decoded_qr_url": qr_url,
        "decoded_barcodes": texts,
        "notes": [
            "地址采用用户确认的注册人正确地址，覆盖旧库缓存中的旧地址。",
            "二维码固定槽位(215,3082)-(509,3376)，294×294；内容规则与电子版一致。",
            "原电子版默认模板 cert/42500948.json 未被修改。",
        ],
    }
    if address_label:
        meta["address_label"] = address_label
    with open(provenance_path, "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    return final, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("regno")
    ap.add_argument("--record", default=None)
    ap.add_argument("--logo", default=None)
    ap.add_argument("--address", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--preview", default=None)
    ap.add_argument("--compare", default=None)
    ap.add_argument("--provenance", default=None)
    ap.add_argument("--logo-max-height", type=int, default=760)
    args = ap.parse_args()
    final, meta = build_full(args.regno, args.record, args.logo, args.address,
                             args.out, args.preview, args.compare, args.provenance,
                             args.logo_max_height)
    print("saved:", meta["out_file"])
    print("size:", meta["size"])
    print("class:", meta["class_no"], "holder:", meta["holder"])
    print("address:", meta["address"])
    print("barcode:", meta["file_barcode"])
    print("code_text:", meta["code_text"])
    print("logo:", meta["logo_file"])
    print("decoded:", meta["decoded_qr_url"])


if __name__ == "__main__":
    main()
