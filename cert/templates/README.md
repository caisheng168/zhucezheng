# 证书模板与版式版本索引

`index.json` 的顶层是一个对象（`schema: 2`）：

```json
{
  "schema": 2,
  "updated": "2027-01-02",
  "source_doc": "……《商标注册证版本变化_整理.md》",
  "evidence_root": "……许瑞表商标注册证实物目录",
  "signers": [ "……" ],
  "versions": [ "……" ],
  "placeholders": [ "……" ]
}
```

## 1. `signers`：签发人模板

按文件**下证时间（printDate）**同时匹配签发人模板与版式版本（注册证、续展证明分别匹配），不需要手动传模板参数。当前多数条目仍只有名称和日期骨架：`config` 为 `null` 的条目会正常参与日期匹配，但真正出图时会明确提示“目前只有名称和日期，版式配置尚未添加”。许瑞表 V2 已加入 `cert/xu_ruibiao_2011.json`，该配置带 `generation_scope=partial`（仅覆盖区域一/二，其余区域由 `tools/replace_xu2011_*.py` 专用预览管线处理）；通用入口 `cert_from_regno.py` 会识别该标记并报错停止，不会输出残缺证书。

每个条目字段：

| 字段 | 说明 |
|---|---|
| `id` | 模板唯一 ID |
| `name` | 签发人/模板名称，例如「申长雨」 |
| `doc_type` | `registration`（注册证）或 `renewal`（续展证明） |
| `effective_from` | 适用下证日期起（含），ISO 日期 |
| `effective_to` | 适用下证日期止（含）；`null` 表示至今/未定截止 |
| `config` | 该签发人的通用版式配置 JSON 路径，相对仓库根目录；`null` 表示待补模板 |
| `version_configs` | 可选，按版式版本 ID 指定专用配置路径，例如 `{"V2": "cert/xu_ruibiao_2011.json"}`；优先于 `config` |
| `date_note` | 考证备注/约数说明，不影响匹配 |

同一 `doc_type` 的有效日期区间不要重叠；重叠会导致自动匹配直接报错。精确交接日尚未确认时，先按考证资料归一到不重叠的近似边界，并 `date_note` 里注明原文区间，后续可随时修订。

当前注册证签发人索引已登记安青虎及之后（更近）的签发人；安青虎之前的薛暮桥、许涤新、无签名期、李继忠、郝志新、白大华、侯林等暂未加入：

- 安青虎：2001-09-01 ~ 2008-02-29，待补模板
- 李建昌：2008-03-01 ~ 2011-04-30，待补模板
- 许瑞表：2011-05-01 ~ 2016-04-30，仅 V2 配了 `cert/xu_ruibiao_2011.json`（`generation_scope=partial`，专用预览），V3 仍待补模板
- 刘俊臣：2016-05-01 ~ 2018-06-07，待补模板
- 申长雨：2018-06-08 ~ 2026-09-29。**V5.1 注册证默认通道为2018版纸质版整证**（`cert/shenchangyu_2018_paper.json` + `tools/build_shen2018_paper_full.py`，按注册号自动匹配、输出完整纸质版）；电子版 `cert/42500948.json` 为**备选版本**（`--electronic`）。V5/V6 尚未配置纸质整版，暂走电子版。
- 陈福利（代）：2026-09-30 ~ 2026-11-11，待补模板
- 陈福利：2026-11-12 起至今，待补模板

续展证明签发人索引仍只保留申长雨，但版式已按两个版本登记：

- 申长雨（续展）：2019-04-01 ~ 2026-11-01，已有模板 `cert/ext_template.json`，对应 `renewal_v3`。

注册证目前有可用配置或专用挂载的签发人为许瑞表（V2 partial）和申长雨（V5/V5.1/V6 电子版 ull，V5.1 默认2018版纸质版整证）。安青虎、李建昌、刘俊臣、陈福利（代）、陈福利仍待补配置。申长雨纸质版默认通道记录在 default_channels.paper_default（V5.1，	ools/build_shen2018_paper_full.py），电子版备选记录在 lternate_channels.electronic_backup；cert_from_regno.py 匹配申长雨 V5.1 时默认调用纸质版，日志提示电子版可用 --electronic 备选；纸质版缺字失败时自动回退电子版并提示。

## 2. `versions`：注册证与续展证明版式版本沿革

记录注册证（`doc_type: registration`）和续展证明（`doc_type: renewal`）的版式版本。注册证来源为 `source_doc` 和实物目录 `evidence_root`；续展证明两个版本按项目负责人 2027-01-02 补充确认登记。日期的版式沿革与签发人各自独立匹配；实际配置按 `versions[].config → signers[].version_configs[版本id] → signers[].config` 的优先级选取，缺少匹配版本配置时明确报错，不回退到其他版式。当前许瑞表 V2 通过 `version_configs` 关联到 `cert/xu_ruibiao_2011.json`（`partial` 预览配置），申长雨续展通过 `version_configs[renewal_v3]` 关联到 `cert/ext_template.json`（`full`）；其余版本 `config` 仍为 `null`。

每个版本条目字段：

| 字段 | 说明 |
|---|---|
| `id` / `name` | 版本编号与名称 |
| `doc_type` | `registration`（注册证）或 `renewal`（续展证明） |
| `effective_from` / `effective_to` | 版式适用日期区间（按索引统一口径归一到不重叠）；`effective_to: null` 表示至今 |
| `signature` / `issuer` | 局长签名形态、发证机关 |
| `features` | 版式关键特征 |
| `config` | 待补的版式配置路径，目前为 `null` |
| `date_note` | 考证备注与原始资料口径 |
| `evidence` / `samples` | 依据章节与实物文件名（相对 `evidence_root`） |

已登记 12 个版本（10 个注册证版本 + 2 个续展证明版本）：

| id | 名称 | 索引日期 | 说明 |
|---|---|---|---|
| V0 | 中央私营企业局双签版 | 1950-01-01 ~ 1952-10-31 | 局长＋副局长双签 |
| V0.5 | 无签名栏版 | 1952-11-01 ~ 1983-02-28 | 1983-01~02 待核，索引归一至 1983-02-28 |
| V1 | 带封面·对开内页版 | 1983-03-01 ~ 2000-12-31 | 结束日期按 V2 约 2001—2002 年改版归一 |
| V2 | A4 单页旧版（浅黄底） | 2001-01-01 ~ 2014-04-30 | 起点为约数；2014-05~12 新旧并行 |
| V3 | A4 新版（白底蓝框） | 2014-05-01 ~ 2016-12-31 | 2014-12-02 公告；2015-01 起大批下发 |
| V4 | 单面版（取消覆膜） | 2017-01-01 ~ 2018-06-07 | 2016-12-30 公告 |
| V5 | 换章换签版（国知局） | 2018-06-08 ~ 2018-11-26 | 改章、改签申长雨 |
| V5.1 | 加二维码/电子证版 | 2018-11-27 ~ 2021-12-31 | 27 日上线查验二维码 |
| V6 | 全面电子证 | 2022-01-01 ~ 2026-09-29 | 停发纸质证，一律电子证 |
| V7 | 陈福利署名版（版式未变） | 2026-09-30 起至今 | 按签名口径归一，版式沿用 V6 |
| renewal_v2 | 第2版 旧版《核准续展注册证明》 | 2002-09-15 ~ 2019-03-31 | 落款“中华人民共和国国家工商行政管理总局商标局”印章；配置待补 |
| renewal_v3 | 第3版 新版《商标续展注册证明》 | 2019-04-01 至今 | 加盖“国家知识产权局商标审查业务章”；申长雨周期已关联 `cert/ext_template.json` |

> 日期口径说明：索引匹配用证书**签名/下证时间**；`date_note` 中同时记录了原始考证资料里的“带签名证书注册日期（约）”。具体差异与证据见 `E:\BaiduSyncdisk\新建文件夹\商标注册证签发局长\商标注册证签发局长沿革_整理.md` 与 `source_doc`。

## 3. `placeholders`：尚未补齐资料的模板类型占位

`placeholders` 只登记尚未掌握版式、适用日期、签发人、样例或字段坐标的文档类型；不会进入 `signers`/`versions`，因此**不参与日期自动匹配，也不会触发渲染**。后续资料齐全后，把占位项迁移到正式的 `signers`/`versions` 条目即可。

当前占位：

| id | 名称 | doc_type | 用途 | 状态 |
|---|---|---|---|---|
| `trademark_change_certificate` | 商标变更证明 | `change` | 核准注册人名义、地址等变更 | 占位待补（`config: null`） |

## 4. 软件化检查

```bash
python tools\cert_status.py            # 查看已配/待补配置、版本覆盖和管线缺口
python tools\cert_status.py --json     # 给未来 API/界面使用
python tools\cert_status.py --strict   # 配置结构或管线脚本存在硬错误时返回非 0
```

配置文件可用 `tools/cert_config.py` 的 `validate_config_file(path)` 做静态预检。`cert/xu_ruibiao_2011.json` 的 `generation_scope=partial` 仅允许作为专用管线中间步骤，通用入口会明确拦截。完整架构说明见 `docs/CERT_SOFTWARE_FRAMEWORK.md`。
