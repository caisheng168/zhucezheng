# -*- coding: utf-8 -*-
"""版式配置预检（软件化框架的基础层）。

本模块只做无副作用的静态检查，供 CLI、`cert_status.py` 以及未来的 API/界面前端调用。
它不负责出图，也不做图像质量判断；目的是在进入渲染前尽早发现：

- JSON 结构缺失、模板文件不存在、输出路径为空；
- `generation_scope` 取值非法或与模板登记状态不一致；
- 字段类型不受 `cert_gen.py` 支持，或字段缺少必要参数；
- 专用管线条目引用了不存在的脚本或配置。

约定
----
`generation_scope`:
- ``full``（缺省）：配置文件可作为通用入口的完整证书版式使用；
- ``partial``：只覆盖部分区域，必须由专用管线补全，通用入口应拒绝直接出图。

返回结构保持纯字典/列表，便于后续 Web API 或桌面端直接序列化。
"""
import json
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# cert_gen.py 当前实际支持并分派实现的字段类型。
# 新增渲染器时请同步更新这里和工具文档。
SUPPORTED_FIELD_TYPES = (
    "pdf417",
    "code39",
    "glyph_line",
    "qr",
    "image",
    "text",
    "goods",
)

# 每种字段需要的最小参数（其余按渲染器默认值处理）。
_FIELD_REQUIRED = {
    "code39": ("format",),
    "glyph_line": ("glyph_dir",),
    "pdf417": (),
    "qr": (),
    "image": (),
    "text": (),
    "goods": (),
}


def _resolve(path, base=None):
    if not path:
        return None
    if os.path.isabs(str(path)):
        return os.path.normpath(str(path))
    return os.path.normpath(os.path.join(base or BASE, str(path)))


def validate_config_file(path, base=None):
    """读取并静态校验一个版式配置，返回可序列化报告。

    报告字段：
      path / exists / scope / valid / errors / warnings / field_count / field_types /
      template / template_exists / output
    """
    base = base or BASE
    full_path = _resolve(path, base)
    report = {
        "path": str(path),
        "full_path": full_path,
        "exists": bool(full_path and os.path.isfile(full_path)),
        "scope": None,
        "valid": False,
        "errors": [],
        "warnings": [],
        "field_count": 0,
        "field_types": {},
        "template": None,
        "template_exists": False,
        "output": None,
    }
    if not report["exists"]:
        report["errors"].append("配置文件不存在")
        return report
    try:
        with open(full_path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        report["errors"].append("JSON 读取失败：%s" % exc)
        return report
    if not isinstance(data, dict):
        report["errors"].append("配置顶层必须是对象")
        return report

    scope = data.get("generation_scope", "full")
    report["scope"] = scope
    if scope not in ("full", "partial"):
        report["errors"].append("generation_scope 只能是 full 或 partial：%r" % (scope,))

    template = data.get("template")
    report["template"] = template
    if not template:
        report["errors"].append("缺少 template 底图路径")
    else:
        template_path = _resolve(template, base)
        report["template_exists"] = os.path.isfile(template_path)
        if not report["template_exists"]:
            report["errors"].append("底图不存在：%s" % template)

    if not data.get("output"):
        report["warnings"].append("未设置 output，调用方必须显式传入输出路径")
    else:
        report["output"] = data.get("output")
        if "%(" in str(data.get("output")):
            # cert_gen 兼容 printf 风格占位符，普通字符串也能用。
            report["warnings"].append("output 含旧式占位符，软件化时应传入显式路径")

    fields = data.get("fields")
    if not isinstance(fields, list) or not fields:
        report["errors"].append("fields 必须是非空数组")
        fields = []
    report["field_count"] = len(fields)
    seen_keys = set()
    for idx, field in enumerate(fields):
        label = "fields[%d]" % idx
        if not isinstance(field, dict):
            report["errors"].append("%s 必须是对象" % label)
            continue
        key = field.get("key")
        typ = field.get("type")
        if not key:
            report["errors"].append("%s 缺少 key" % label)
        elif key in seen_keys:
            # 同一 key 可以有多条字段（例如 Code39 + glyph_line 都写 reg_no），
            # 这是合法的多渲染层用法，不产生告警。
            pass
        else:
            seen_keys.add(key)
        if typ not in SUPPORTED_FIELD_TYPES:
            report["errors"].append("%s 使用了未支持的字段类型：%r" % (label, typ))
            continue
        report["field_types"][typ] = report["field_types"].get(typ, 0) + 1
        if "region" not in field and typ != "image":
            report["warnings"].append("%s(%s) 未提供 region" % (label, typ))
        for req in _FIELD_REQUIRED.get(typ, ()):
            if not field.get(req):
                report["errors"].append("%s(%s) 缺少必要参数 %s" % (label, typ, req))
        if typ == "glyph_line":
            gd = _resolve(field.get("glyph_dir"), base)
            if gd and not os.path.isdir(gd):
                report["errors"].append("%s glyph_dir 不存在：%s" % (label, field.get("glyph_dir")))
        if field.get("font_path"):
            fp = _resolve(field.get("font_path"), base)
            if fp and not os.path.isfile(fp) and not os.path.isfile(os.path.join("C:/Windows/Fonts", os.path.basename(str(field.get("font_path"))))):
                report["warnings"].append("%s font_path 不存在：%s" % (label, field.get("font_path")))

    report["valid"] = not report["errors"]
    return report


def summarize_configs(cert_dir=None, base=None, paths=None):
    """汇总版式配置报告。

    软件化后 ``cert/`` 目录还会放 license/napcat/临时抓取数据等非版式 JSON，
    因此不再盲扫整个目录。传 ``paths`` 时只校验这些配置；不传时只扫描
    带 ``template`` 或 ``fields`` 字段、且看起来像版式配置的 JSON。
    """
    base = base or BASE
    if paths:
        return [validate_config_file(p, base=base) for p in sorted(set(paths))]
    cert_dir = cert_dir or os.path.join(base, "cert")
    reports = []
    if not os.path.isdir(cert_dir):
        return reports
    for name in sorted(os.listdir(cert_dir)):
        if not name.endswith(".json") or name.startswith("_"):
            continue
        full = os.path.join(cert_dir, name)
        try:
            with open(full, encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            continue
        # 只把真正的版式配置纳入检查；忽略 license.json、napcat.json 等旁支配置。
        if not isinstance(raw, dict) or not ("template" in raw and "fields" in raw):
            continue
        reports.append(validate_config_file(os.path.join("cert", name), base=base))
    return reports
