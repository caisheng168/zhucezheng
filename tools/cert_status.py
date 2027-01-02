# -*- coding: utf-8 -*-
"""证书能力/配置状态检查器（软件化框架的只读入口）。

用途
----
在软件界面或 API 启动生成任务前，先回答三个问题：

1. 哪些日期/签发人/版式有配置，哪些还是空的？
2. 哪些配置是完整可渲染（full），哪些只是专用管线的一部分（partial）？
3. 哪些专用原型脚本还存在、哪些环节尚未参数化/产品化？

本模块只读，不改图、不发网络请求。输出同时支持文本和 JSON，方便后续
桌面端/Web 后端直接复用 ``collect_status()`` 的结果。

退出码
------
- 0：检查完成（即使存在待补模板）；
- 1：使用 ``--strict`` 且发现无效配置/缺失脚本等硬错误。
"""
import argparse
import json
import os
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

from cert_config import SUPPORTED_FIELD_TYPES, summarize_configs, validate_config_file
from cert_templates import INDEX_PATH, BASE, _load_raw, load_index, load_placeholders, load_versions

PIPELINE_INDEX = os.path.join(BASE, "cert", "pipelines", "index.json")


def _rel(path):
    if not path:
        return None
    try:
        rel = os.path.relpath(path, BASE)
    except Exception:
        return str(path)
    return rel.replace("\\", "/")


def _config_brief(path, cache):
    """返回配置是否存在、scope、校验结果和字段统计。"""
    if not path:
        return {"path": None, "exists": False, "scope": None, "valid": False, "error": "未配置"}
    rel = _rel(path if os.path.isabs(path) else os.path.join(BASE, path))
    if rel not in cache:
        cache[rel] = validate_config_file(rel)
    r = cache[rel]
    return {
        "path": rel,
        "exists": r["exists"],
        "scope": r["scope"],
        "valid": r["valid"],
        "field_count": r["field_count"],
        "field_types": r["field_types"],
        "errors": r["errors"],
        "warnings": r["warnings"],
    }


def _load_pipelines():
    if not os.path.isfile(PIPELINE_INDEX):
        return {"exists": False, "path": _rel(PIPELINE_INDEX), "pipelines": [], "error": "尚未建立管线注册表"}
    try:
        with open(PIPELINE_INDEX, encoding="utf-8") as f:
            raw = json.load(f)
        pipes = raw.get("pipelines") if isinstance(raw, dict) else raw
        if not isinstance(pipes, list):
            raise ValueError("pipelines 必须是数组")
        return {"exists": True, "path": _rel(PIPELINE_INDEX), "pipelines": pipes, "error": None}
    except Exception as exc:
        return {"exists": True, "path": _rel(PIPELINE_INDEX), "pipelines": [], "error": str(exc)}


def collect_status():
    """汇总模板、配置、管线与软件化缺口，返回纯 JSON 兼容字典。"""
    signer_entries = load_index(INDEX_PATH)
    version_entries = load_versions(INDEX_PATH)
    placeholder_entries = load_placeholders(INDEX_PATH)
    pipe_info = _load_pipelines()

    # 只校验索引/管线真正引用到的版式配置，避免把 license.json、napcat.json、
    # 临时抓取 JSON 误判为坏模板。
    refs = set()
    for entry in signer_entries:
        if entry.get("config"):
            refs.add(entry["config"])
        refs.update((entry.get("version_configs") or {}).values())
    for entry in version_entries:
        if entry.get("config"):
            refs.add(entry["config"])
    for entry in placeholder_entries:
        if entry.get("config"):
            refs.add(entry["config"])
    for p in pipe_info["pipelines"]:
        if p.get("config"):
            refs.add(p["config"])
    refs = {
        _rel(p if os.path.isabs(str(p)) else os.path.join(BASE, str(p)))
        for p in refs if p
    }
    config_reports = summarize_configs(paths=sorted(refs))
    cache = {r["path"]: r for r in config_reports}

    signers = []
    for entry in signer_entries:
        vcs = entry.get("version_configs") or {}
        signers.append({
            "id": entry["id"],
            "name": entry["name"],
            "doc_type": entry["doc_type"],
            "effective_from": entry["effective_from"].isoformat(),
            "effective_to": entry["effective_to"].isoformat() if entry["effective_to"] else None,
            "config": _config_brief(entry.get("config"), cache),
            "version_configs": {
                vid: _config_brief(path, cache) for vid, path in sorted(vcs.items())
            },
            "date_note": entry.get("date_note", ""),
        })

    versions = []
    for entry in version_entries:
        versions.append({
            "id": entry["id"],
            "name": entry["name"],
            "doc_type": entry["doc_type"],
            "effective_from": entry["effective_from"].isoformat(),
            "effective_to": entry["effective_to"].isoformat() if entry["effective_to"] else None,
            "config": _config_brief(entry.get("config"), cache),
            "signer_configs": [],
            "signature": entry.get("signature", ""),
            "issuer": entry.get("issuer", ""),
            "features": entry.get("features", ""),
            "date_note": entry.get("date_note", ""),
        })
    for version in versions:
        for signer in signers:
            mapped = signer["version_configs"].get(version["id"])
            if mapped:
                version["signer_configs"].append({
                    "signer_id": signer["id"],
                    "signer_name": signer["name"],
                    "config": mapped,
                })

    placeholders = []
    for entry in placeholder_entries:
        placeholders.append({
            "id": entry["id"],
            "name": entry["name"],
            "doc_type": entry["doc_type"],
            "purpose": entry.get("purpose", ""),
            "status": entry.get("status", "placeholder"),
            "config": _config_brief(entry.get("config"), cache) if entry.get("config") else None,
            "date_note": entry.get("date_note", ""),
            "evidence": entry.get("evidence", ""),
        })

    pipelines = []
    for p in pipe_info["pipelines"]:
        steps = []
        for idx, step in enumerate(p.get("steps") or []):
            sc = step.get("script")
            sp = os.path.join(BASE, sc) if sc else None
            steps.append({
                "id": step.get("id") or "step%d" % idx,
                "kind": step.get("kind"),
                "script": sc,
                "exists": bool(sp and os.path.isfile(sp)),
                "note": step.get("note", ""),
            })
        cfg = _config_brief(p.get("config"), cache) if p.get("config") else None
        pipelines.append({
            "id": p.get("id"),
            "name": p.get("name"),
            "doc_type": p.get("doc_type"),
            "version_ids": p.get("version_ids") or [],
            "status": p.get("status"),
            "parameterized": bool(p.get("parameterized")),
            "config": cfg,
            "entrypoint": p.get("entrypoint"),
            "steps": steps,
            "gaps": p.get("gaps") or [],
        })

    # 供未来软件 UI 展示的软件层就绪度。这里只记录事实性的当前状态，
    # 新增模块后请同步更新。
    layers = [
        {"id": "cli_single", "name": "单号命令行入口", "state": "ready",
         "detail": "tools/cert_from_regno.py 可用；网络抓取与 JSON 输入均走此入口。申长雨 V5.1 注册证默认出纸质版整证并提示电子版备选（--electronic）。"},
        {"id": "online_fetch", "name": "官方数据抓取适配器", "state": "partial",
         "detail": "可用，但绑定 Windows Edge/CDP 与本机 Node 路径，软件发布前需改为可配置适配器。"},
        {"id": "template_registry", "name": "模板/版式日期注册表", "state": "ready",
         "detail": "cert_templates.resolve_format 已支持签发人×版式版本匹配及版本级配置覆盖。"},
        {"id": "config_preflight", "name": "配置静态预检", "state": "ready",
         "detail": "tools/cert_config.py 检查底图、字段类型、glyph 目录和 partial 配置。"},
        {"id": "render_engine", "name": "配置驱动渲染引擎", "state": "ready",
         "detail": "支持字段类型：%s。" % ", ".join(SUPPORTED_FIELD_TYPES)},
        {"id": "full_templates", "name": "完整版式配置库", "state": "partial",
         "detail": "当前完整配置只有申长雨注册证与续展证明；其余历史签发人/版本仍为待补，许瑞表 V2 仅为 partial 专用预览。"},
        {"id": "specialized_pipeline", "name": "专用多区域管线", "state": "partial",
         "detail": "许瑞表 V2 七区域原型脚本已在仓库；申长雨 V5.1 纸质版已有整证默认入口（build_shen2018_paper_full.py），但字形/版式覆盖仍有限、属原型；电子版 cert/42500948.json 为备选。"},
        {"id": "qa_gate", "name": "自动质量门禁", "state": "partial",
         "detail": "已有条形码/二维码解码与图像对比人工脚本，尚未整合为每次渲染后的强制 QA 流程。"},
        {"id": "batch_queue", "name": "批量任务/队列/重试", "state": "empty",
         "detail": "当前逐次命令行执行，没有任务表、并发队列、断点续跑。"},
        {"id": "api_service", "name": "HTTP API/服务层", "state": "empty", "detail": "尚未建立。"},
        {"id": "desktop_ui", "name": "桌面端/图形界面", "state": "empty", "detail": "尚未建立。"},
        {"id": "packaging", "name": "依赖与发行打包", "state": "empty",
         "detail": "当前依赖 Python/Node/Edge/字体/外部参考图，需整理为安装包或部署清单。"},
    ]

    full_configs = [r for r in config_reports if r["scope"] == "full" and r["valid"]]
    partial_configs = [r for r in config_reports if r["scope"] == "partial" and r["valid"]]
    summary = {
        "configs_total": len(config_reports),
        "configs_valid": len([r for r in config_reports if r["valid"]]),
        "configs_full_valid": len(full_configs),
        "configs_partial_valid": len(partial_configs),
        "signers_total": len(signers),
        "signers_with_config": len([
            s for s in signers
            if s["config"]["exists"] or any(v["exists"] for v in s["version_configs"].values())
        ]),
        "versions_total": len(versions),
        "placeholders_total": len(placeholders),
        # 版本覆盖包含两种挂法：版本公共 config，或签发人×版本 version_configs。
        "versions_with_config": len([
            v for v in versions
            if v["config"]["exists"] or any(x["config"]["exists"] for x in v["signer_configs"])
        ]),
        "pipelines_total": len(pipelines),
        "pipelines_available": len([p for p in pipelines if p["status"] == "available"]),
        "pipelines_prototype": len([p for p in pipelines if p["status"] == "prototype"]),
        "errors": sum(1 for r in config_reports if not r["valid"]),
    }
    return {
        "schema": 1,
        "base": BASE,
        "supported_field_types": list(SUPPORTED_FIELD_TYPES),
        "summary": summary,
        "configs": config_reports,
        "signers": signers,
        "versions": versions,
        "placeholders": placeholders,
        "pipelines": {
            "exists": pipe_info["exists"],
            "path": pipe_info["path"],
            "error": pipe_info["error"],
            "items": pipelines,
        },
        "software_layers": layers,
    }


def _print_text(st):
    s = st["summary"]
    print("证书引擎状态（只读检查）")
    print("=" * 60)
    print("配置：%d 个，校验通过 %d 个（full=%d，partial=%d，错误=%d）" % (
        s["configs_total"], s["configs_valid"], s["configs_full_valid"],
        s["configs_partial_valid"], s["errors"]))
    for r in st["configs"]:
        mark = "OK" if r["valid"] else "ERROR"
        print("  [%s] %-34s scope=%-7s fields=%d" % (
            mark, r["path"], r["scope"], r["field_count"]))
        for e in r["errors"]:
            print("      ! %s" % e)
        for w in r["warnings"]:
            print("      * %s" % w)
    print("\n签发人索引（%d 个，有配置 %d 个）" % (s["signers_total"], s["signers_with_config"]))
    for x in st["signers"]:
        cfg = x["config"]
        vcs = x["version_configs"]
        parts = []
        if cfg["exists"]:
            parts.append("config=%s(%s)" % (cfg["path"], cfg["scope"]))
        if vcs:
            parts.append("version_configs=" + ", ".join(
                "%s→%s" % (vid, (v["path"] or "缺失")) for vid, v in vcs.items()))
        what = "；".join(parts) if parts else "待补模板"
        end = x["effective_to"] or "至今"
        print("  %-10s %s ~ %s : %s" % (x["name"], x["effective_from"], end, what))
    print("\n版式版本索引（%d 个，有配置/专用挂载 %d 个）" % (
        s["versions_total"], s["versions_with_config"]))
    for v in st["versions"]:
        cfg = v["config"]
        what = "%s(%s)" % (cfg["path"], cfg["scope"]) if cfg["exists"] else "config=待补"
        for mapped in v.get("signer_configs") or []:
            m = mapped["config"]
            if m["exists"]:
                what += "；%s专用=%s(%s)" % (mapped["signer_name"], m["path"], m["scope"])
        print("  %-4s %s : %s" % (v["id"], v["name"], what))
    if st.get("placeholders"):
        print("\n占位模板（%d 个，尚未参与日期匹配）" % len(st["placeholders"]))
        for p in st["placeholders"]:
            print("  %-12s %s [%s] : %s" % (
                p["id"], p["name"], p["doc_type"],
                p.get("purpose") or "待补说明"))
    print("\n管线注册表：%s" % (st["pipelines"]["path"] or "不存在"))
    if st["pipelines"]["error"]:
        print("  ! %s" % st["pipelines"]["error"])
    for p in st["pipelines"]["items"]:
        print("  [%s] %s（%s）" % (p["status"], p["name"], p["id"]))
        for step in p["steps"]:
            print("      %s %s%s" % (
                "OK" if step["exists"] else "MISSING",
                step["script"] or step["id"],
                " - " + step["note"] if step["note"] else ""))
        for g in p["gaps"]:
            print("      gap: %s" % g)
    print("\n软件化层级")
    for layer in st["software_layers"]:
        print("  [%-7s] %-20s %s" % (layer["state"], layer["name"], layer["detail"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description="检查证书模板、配置、管线和软件化缺口（只读）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--strict", action="store_true", help="存在无效配置/缺失脚本时返回 1")
    args = ap.parse_args(argv)
    st = collect_status()
    if args.json:
        print(json.dumps(st, ensure_ascii=False, indent=2))
    else:
        _print_text(st)
    hard_errors = st["summary"]["errors"] > 0
    for p in st["pipelines"]["items"]:
        if p["config"] and p["config"].get("errors"):
            hard_errors = True
        if any(not s["exists"] for s in p["steps"]):
            hard_errors = True
    if args.strict and hard_errors:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
