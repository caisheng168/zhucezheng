# -*- coding: utf-8 -*-
"""证书模板库：按文件下证时间（printDate）自动匹配签发人模板与版式版本。

匹配维度：
- ``signers``：签发表/签发人模板（姓名、印章、签名周期）；
- ``versions``：注册证与续展证明版式沿革（决定条码、版面、字段名等格式）；
- ``placeholders``：尚未补齐版式/日期的文档类型占位（如商标变更证明），不参与日期匹配。

真正出图时使用 :func:`resolve_format`：先按 printDate 分别匹配签发人与版式版本，
再按“版式公共配置 → 签发人×版式专用配置 → 签发人默认配置”的优先级选出配置文件。
这样旧签发周期内的 V3 日期不会误套 V2 旧版式，也不会因只登记了签发人而不校验版本。
"""
import datetime as dt
import json
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_PATH = os.path.join(BASE, "cert", "templates", "index.json")
DOC_LABELS = {"registration": "注册证", "renewal": "续展证明", "change": "商标变更证明"}


class TemplateError(RuntimeError):
    """模板索引/匹配错误。"""


def _to_date(value, label):
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value or "").strip()[:10])
    except Exception:
        raise TemplateError("%s 不是 ISO 日期：%r" % (label, value))


def _load_raw(path=None):
    path = path or INDEX_PATH
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise TemplateError("找不到模板索引：%s" % path)
    except Exception as e:
        raise TemplateError("模板索引读取失败：%s" % e)


def _index_items(raw, key, path):
    if isinstance(raw, dict):
        items = raw.get(key)
        if not isinstance(items, list):
            raise TemplateError("模板索引缺少 %s 数组：%s" % (key, path))
        return items
    if isinstance(raw, list) and key == "signers":
        return raw
    raise TemplateError("模板索引必须是 JSON 数组或含 signers/versions 的索引对象：%s" % path)


def load_index(path=None):
    path = path or INDEX_PATH
    raw = _load_raw(path)
    items = _index_items(raw, "signers", path)

    entries = []
    seen = set()
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise TemplateError("模板索引第 %d 项不是对象" % (i + 1))
        eid = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        doc_type = str(item.get("doc_type") or "").strip()
        raw_config = item.get("config")
        config = str(raw_config).strip() if raw_config is not None else ""
        if not (eid and name and doc_type):
            raise TemplateError("模板索引第 %d 项缺少 id/name/doc_type" % (i + 1))
        if eid in seen:
            raise TemplateError("模板索引中 id 重复：%s" % eid)
        start = _to_date(item.get("effective_from"), "%s.effective_from" % eid)
        raw_end = item.get("effective_to")
        if raw_end is None or str(raw_end).strip() in ("", "—", "-", "至今"):
            end = None
        else:
            end = _to_date(raw_end, "%s.effective_to" % eid)
        if end is not None and start > end:
            raise TemplateError("模板 %s 的有效期起止颠倒：%s ~ %s" % (eid, start, end))
        seen.add(eid)
        # 可选：同一签发人跨多个版式时，按版式 id 指定专用配置。
        # 例：许瑞表任职期跨 V2（2001-2014-04）与 V3（2014-05 起），
        # 只有 V2 有 ``xu_ruibiao_2011`` 配置，V3 必须给出独立配置或报错。
        raw_vc = item.get("version_configs") or {}
        if not isinstance(raw_vc, dict):
            raise TemplateError("模板 %s 的 version_configs 必须是对象" % eid)
        version_configs = {}
        for vid, cfg in raw_vc.items():
            vid = str(vid).strip()
            if not vid:
                raise TemplateError("模板 %s 的 version_configs 含空版本 id" % eid)
            cfg = str(cfg).strip() if cfg is not None else ""
            version_configs[vid] = cfg or None
        entries.append({
            "id": eid,
            "name": name,
            "doc_type": doc_type,
            "effective_from": start,
            "effective_to": end,
            "config": config or None,
            "version_configs": version_configs,
            "date_note": str(item.get("date_note") or "").strip(),
        })
    return entries


def _available_text(entries, doc_type):
    matched = [e for e in entries if e["doc_type"] == doc_type]
    if not matched:
        return "无"
    return "；".join(
        "%s[%s] %s~%s%s" % (
            e["name"], e["id"], e["effective_from"].isoformat(),
            e["effective_to"].isoformat() if e["effective_to"] else "至今",
            "" if e.get("config") else "（待补模板）",
        )
        for e in matched
    )


def resolve_template(doc_type, issue_date, index_path=None):
    """按文件下证日期返回唯一匹配的模板条目；无匹配/多匹配时报错。"""
    d = _to_date(issue_date, "下证日期")
    entries = load_index(index_path)
    label = DOC_LABELS.get(doc_type, doc_type)
    matches = [
        e for e in entries
        if e["doc_type"] == doc_type
        and e["effective_from"] <= d
        and (e["effective_to"] is None or d <= e["effective_to"])
    ]
    if not matches:
        raise TemplateError(
            "下证日期 %s 没有可用的%s模板；现有模板：%s"
            % (d.isoformat(), label, _available_text(entries, doc_type))
        )
    if len(matches) > 1:
        ids = "、".join("%s(%s)" % (e["name"], e["id"]) for e in matches)
        raise TemplateError(
            "下证日期 %s 同时匹配多个%s模板：%s"
            % (d.isoformat(), label, ids)
        )
    return matches[0]


def load_versions(path=None):
    """读取证书版式版本索引（registration / renewal 的日期区间）。"""
    path = path or INDEX_PATH
    raw = _load_raw(path)
    if not isinstance(raw, dict):
        return []
    items = raw.get("versions")
    if items is None:
        return []
    if not isinstance(items, list):
        raise TemplateError("模板索引的 versions 必须是 JSON 数组：%s" % path)

    versions = []
    seen = set()
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise TemplateError("版式版本第 %d 项不是对象" % (i + 1))
        vid = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        doc_type = str(item.get("doc_type") or "registration").strip()
        if not (vid and name):
            raise TemplateError("版式版本第 %d 项缺少 id/name" % (i + 1))
        if vid in seen:
            raise TemplateError("版式版本中 id 重复：%s" % vid)
        start = _to_date(item.get("effective_from"), "%s.effective_from" % vid)
        raw_end = item.get("effective_to")
        if raw_end is None or str(raw_end).strip() in ("", "—", "-", "至今"):
            end = None
        else:
            end = _to_date(raw_end, "%s.effective_to" % vid)
        if end is not None and start > end:
            raise TemplateError("版式版本 %s 的有效期起止颠倒：%s ~ %s" % (vid, start, end))
        raw_config = item.get("config")
        config = str(raw_config).strip() if raw_config is not None else ""
        samples = item.get("samples") or []
        if not isinstance(samples, list):
            raise TemplateError("版式版本 %s 的 samples 必须是数组" % vid)
        seen.add(vid)
        versions.append({
            "id": vid,
            "name": name,
            "doc_type": doc_type,
            "effective_from": start,
            "effective_to": end,
            "signature": str(item.get("signature") or "").strip(),
            "issuer": str(item.get("issuer") or "").strip(),
            "features": str(item.get("features") or "").strip(),
            "date_note": str(item.get("date_note") or "").strip(),
            "evidence": str(item.get("evidence") or "").strip(),
            "samples": [str(s) for s in samples],
            "config": config or None,
        })
    return versions


def load_placeholders(path=None):
    """读取尚未补齐日期/版式的文档类型占位项。

    这些条目只用于状态面板和后续模板准备清单，不进入 ``signers`` / ``versions``，
    因此不会参与日期匹配，也不会被误当成可出图配置。
    """
    path = path or INDEX_PATH
    raw = _load_raw(path)
    if not isinstance(raw, dict):
        return []
    items = raw.get("placeholders") or []
    if not isinstance(items, list):
        raise TemplateError("模板索引的 placeholders 必须是 JSON 数组：%s" % path)
    result = []
    seen = set()
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise TemplateError("占位模板第 %d 项不是对象" % (i + 1))
        pid = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        doc_type = str(item.get("doc_type") or "").strip()
        if not (pid and name and doc_type):
            raise TemplateError("占位模板第 %d 项缺少 id/name/doc_type" % (i + 1))
        if pid in seen:
            raise TemplateError("占位模板中 id 重复：%s" % pid)
        seen.add(pid)
        raw_config = item.get("config")
        result.append({
            "id": pid,
            "name": name,
            "doc_type": doc_type,
            "purpose": str(item.get("purpose") or "").strip(),
            "status": str(item.get("status") or "placeholder").strip(),
            "config": str(raw_config).strip() if raw_config else None,
            "date_note": str(item.get("date_note") or "").strip(),
            "evidence": str(item.get("evidence") or "").strip(),
        })
    return result


def _available_version_text(versions, doc_type):
    matched = [v for v in versions if v["doc_type"] == doc_type]
    if not matched:
        return "无"
    return "；".join(
        "%s[%s] %s~%s" % (
            v["name"], v["id"], v["effective_from"].isoformat(),
            v["effective_to"].isoformat() if v["effective_to"] else "至今",
        )
        for v in matched
    )


def resolve_version(issue_date, doc_type="registration", index_path=None):
    """按文件下证日期返回唯一匹配的版式版本条目。"""
    d = _to_date(issue_date, "下证日期")
    versions = load_versions(index_path)
    label = DOC_LABELS.get(doc_type, doc_type)
    matches = [
        v for v in versions
        if v["doc_type"] == doc_type
        and v["effective_from"] <= d
        and (v["effective_to"] is None or d <= v["effective_to"])
    ]
    if not matches:
        raise TemplateError(
            "下证日期 %s 没有可用的%s版式版本；已登记版本：%s"
            % (d.isoformat(), label, _available_version_text(versions, doc_type))
        )
    if len(matches) > 1:
        ids = "、".join("%s(%s)" % (v["name"], v["id"]) for v in matches)
        raise TemplateError(
            "下证日期 %s 同时匹配多个%s版式版本：%s"
            % (d.isoformat(), label, ids)
        )
    return matches[0]


def resolve_format(doc_type, issue_date, index_path=None):
    """按证书时间同时匹配“签发人”和“版式版本”，解析最终版式配置。

    这里的时间统一取文件下证时间 ``printDate``（与 ``cert_from_regno.py`` 一致），
    返回值：

    - ``signer``：签发人模板原始条目（用于日志/元数据）；
    - ``version``：注册证/续展证明版式版本条目；索引没有对应版本维度时为 ``None``；
    - ``config``：最终采用的配置路径，可能为 ``None``（表示该日期组合待补）；
    - ``config_source``：配置来源，便于排查，取 ``version`` / ``signer_version`` /
      ``signer`` / ``missing`` 之一。

    配置优先级（从高到低）：
    1. ``versions[].config``：版式自身跨签发人的公共配置；
    2. ``signers[].version_configs[版本 id]``：签发人×版式专用配置；
    3. ``signers[].config``：签发人默认配置（向后兼容申长雨多版式复用一套模板）。

    如果匹配到版本但该组合没有配置，不要回退去套旧版式，直接返回
    ``config=None`` 并由调用方报错；否则 2014-05 之后的 V3 注册证会被误用
    V2 版式，或续展第3版会被误用旧版式。
    """
    signer = resolve_template(doc_type, issue_date, index_path)
    version = None
    if doc_type in ("registration", "renewal"):
        version = resolve_version(issue_date, doc_type, index_path)

    config = None
    source = "missing"
    # 1) 版式公共配置
    if version and version.get("config"):
        config = version["config"]
        source = "version"
    # 2) 签发人×版式专用配置（V2 许瑞表专用配置走这里）
    if not config and version:
        cfg = (signer.get("version_configs") or {}).get(version["id"])
        if cfg:
            config = cfg
            source = "signer_version"
    # 3) 签发人默认配置（兼容现有申长雨注册证等）
    if not config and signer.get("config"):
        config = signer["config"]
        source = "signer"

    return {
        "signer": signer,
        "version": version,
        "config": config,
        "config_source": source,
    }


def load_config(entry, base=None):
    """读取模板条目指向的版式 JSON；仅有名称和日期、尚未补模板的条目会明确报错。"""
    p = entry.get("config")
    if not p:
        raise TemplateError(
            "模板 %s（%s）目前只有名称和日期，版式配置尚未添加"
            % (entry.get("name"), entry.get("id"))
        )
    if not os.path.isabs(p):
        p = os.path.join(base or BASE, p)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise TemplateError("模板配置文件不存在：%s" % p)
    except Exception as e:
        raise TemplateError("模板配置读取失败：%s" % e)

