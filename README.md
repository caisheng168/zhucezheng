# 商标注册证 / 续展证明生成技能

给一个 8 位商标注册号，自动从官方公示库反查要素，套模板出图。

| 注册证 | 续展证明 |
|---|---|
| ![注册证](docs/preview-registration.jpg) | ![续展证明](docs/preview-renewal.jpg) |

两套版式共用一套渲染引擎；左上小字编码与右上证号数字使用从参考票面提取的位图字形，其余字段使用标定字体；输出的 PDF417、二维码可被扫码枪/手机正常识别。

---

## 能做什么

| 能力 | 说明 |
|---|---|
| 一号出图 | `python tools\cert_from_regno.py 42500948` 一条命令出注册证 |
| 自动分派 | 查号时先看名下有没有续展记录：有就出续展证明，没有就出注册证 |
| 全要素还原 | PDF417、小字编码、二维码、商标图样、商品项目、注册人/地址、两个日期 |
| 版式精确 | 字段坐标、字号、字距、字重、横向压缩比都从实物票面标定，不是目测 |
| 防错校验 | 按文件下证时间（printDate）自动匹配模板，没有可用模板时直接报错 |
| 批量调用 | 支持 `--json` 喂已知字段（跳过网络）、`--quiet` 只吐路径，方便插件集成 |

## 快速开始

```bash
# 1. 装 Python 依赖
pip install pillow numpy pdf417gen qrcode zxing-cpp

# 2. 装字体（关键，缺了数字字形会变宽变粗）
copy assets\fonts\AdobeSongStd-Light.otf C:\Windows\Fonts\

# 3. 跑一个号
python tools\cert_from_regno.py 31629863
```

看到 `[4/4] 输出 ...` 就成功了。申长雨 V5.1 注册证默认出纸质版整证，图在 `assets/cert/shenchangyu_2018_paper/full_31629863.png`；日志会提示电子版可通过 `--electronic` 备选。

验证续展：

```bash
python tools\cert_from_regno.py 15615867 --renewal
```

> 需要 **Node.js 22+**（脚本用内置 `fetch`/`WebSocket`，无 npm 依赖）和 **Edge**（Windows 自带）。抓取走无头 Edge + CDP，因为数据源有瑞数 WAF，纯 HTTP 请求会被挡。
>
> 位图字形已随仓库放在 `assets/cert/glyphs/`（左上 TMZC 小字）和 `assets/cert/glyphs_no/`（右上证号数字），正常出图不需要重新提取。需要换参考票面时再运行 `tools/extract_code_glyphs.py` / `tools/extract_certno_glyphs.py`。

## 命令

```bash
# 自动分派（有续展记录出续展，否则出注册证）
python tools\cert_from_regno.py 15615867

# 强制续展（名下没有续展记录会报错，不降级）
python tools\cert_from_regno.py 15615867 --renewal

# 指定输出路径 + 只吐路径（给插件用）
python tools\cert_from_regno.py 15615867 --out D:\tmp\a.jpg --quiet

# 用已抓好的字段直接出图（跳过网络）
python tools\cert_from_regno.py 15615867 --json cert\某号.json

# 调整商标图样大小（1.0 = 原始图样尺寸）
python tools\cert_from_regno.py 63724439 --logo-scale 1.5

# 申长雨 V5.1 注册证：默认纸质版；需要电子版备选时显式指定
python tools\cert_from_regno.py 31629863 --electronic --out D:\tmp\a.jpg

# 强制纸质版（未配置纸质版的版式/签发人会报错）
python tools\cert_from_regno.py 31629863 --paper
```

退出码：`0` 成功，`2` 失败（stderr 里是 `ERROR: ...`）。

模板选择不需要传参数：脚本读取 `cert/templates/index.json`，按文件下证时间 `printDate` 同时匹配签发人（`signers`）与版式版本（`versions`，注册证已登记 V0 至 V7，续展证明已登记第 2 版/第 3 版）；版式配置优先取 `versions[].config`，其次取 `signers[].version_configs[版本id]`，最后才回退 `signers[].config`。商标变更证明目前仅在 `placeholders` 中占位，不参与日期匹配和出图。新增模板时填写对应日期区间与配置路径即可，字段说明见 [cert/templates/README.md](cert/templates/README.md)。注册证出图日志会打印命中的签发人、版式版本及配置来源（`[模板] ...` / `[版本] Vx ...` / `[版式] ...`）；缺少匹配版式配置会报错，不会回退到其他版式。**申长雨 V5.1 注册证默认走2018版纸质版整证通道**（`tools/build_shen2018_paper_full.py`，会打印电子版备选提醒）；需要电子版时加 `--electronic` 使用 `cert/42500948.json`，也可用 `--paper` 强制纸质版。申长雨 V5/V6 尚未配置纸质整版，暂走电子版；纸质版缺字时会在日志说明并自动回退电子版备选。当前只有许瑞表 V2 专用预览配置 `cert/xu_ruibiao_2011.json`（`generation_scope=partial`，仅覆盖左上/右上字段，由 `tools/replace_xu2011_*.py` 补全其余区域），直接走通用入口时会明确提示“仅覆盖部分区域”并停止，避免输出残留底版旧字段的图。

## 软件化准备

仓库已搭好软件化的基础框架，当前能力/缺口可以一条命令检查：

```bash
python tools\cert_status.py            # 人类可读状态矩阵
python tools\cert_status.py --json     # 供未来 API/界面读取的 JSON
python tools\cert_status.py --strict   # 配置/管线脚本存在硬错误时返回非 0
```

- 架构与分层说明：[docs/CERT_SOFTWARE_FRAMEWORK.md](docs/CERT_SOFTWARE_FRAMEWORK.md)
- 模板/版式日期注册表：[cert/templates/README.md](cert/templates/README.md)
- 专用管线登记与缺口：[cert/pipelines/README.md](cert/pipelines/README.md)
- 缺少内容/待补参考图清单：[docs/CERT_MISSING_CONTENT.md](docs/CERT_MISSING_CONTENT.md)
- 配置静态预检：`tools/cert_config.py`（`validate_config_file` / `summarize_configs`）
- 管线注册表：`cert/pipelines/index.json`（记录 available/prototype 管线、步骤与 gaps）

当前已具备：配置驱动渲染引擎、模板/版式日期匹配、配置预检、单号 CLI、申长雨续展完整配置、申长雨 V5.1 注册证默认2018版纸质版整证通道（31629863样本）及电子版备选配置 `cert/42500948.json`（`--electronic`）、许瑞表 V2 七区域样本原型。
仍为空/待产品化：历史签发人及多数版式配置、许瑞表通用参数化管线、一键专用管线执行器、自动 QA 门禁、批量队列、HTTP API、桌面界面与发行打包。

## 工作原理

```
8 位注册号
   │
   ├─ 旧库 wsgs.sbj.cnipa.gov.cn ──→ rows（可能同时有注册证 + 续展证明）
   │       └─ CDP 驱动无头 Edge 过瑞数 WAF
   │
   ├─ 新门户 pub.sbj.cnipa.gov.cn ──→ 旧库没记录时枚举 barCode 兜底
   │
   ├─ 分派：有 XZHZ 记录 → 续展证明，否则 → 注册证
   │
   ├─ 模板库 cert/templates/index.json
   │        按 printDate 匹配 effective_from ~ effective_to 的模板条目
   │
   └─ 渲染引擎（配置驱动）
          擦除原字段 → 按标定的字号/字距/压缩比重绘 → 重画 PDF417/二维码 → 输出 JPG
          其中左上小字编码、右上证号数字优先用参考票面提取的位图字形排版
```

编码规则：

| 版式 | 条码串 | 小字 |
|---|---|---|
| 注册证 | `B{版式码}TMZC{注册号左补零到12位}ZCZC01000{序号}` | `*TMZC{注册号}D01T{printDate YYMMDD}*` |
| 续展证明 | `B1021TMXZ{15位申请号}XZHZ01{序号}` | `*TMXZ{15位申请号}XZHZ01*` |

## 目录结构

```
tools/
  cert_gen.py           渲染引擎（配置驱动，读 JSON 画图）
  cert_from_regno.py    ★ 主入口：查号 → 取要素 → 出图
  cert_templates.py     模板 / 版式版本索引解析与日期匹配
  cert_config.py        版式配置静态预检（软件化基础层）
  cert_status.py        只读能力状态检查（文本 / --json）
  replace_xu2011_*.py   许瑞表 V2 七区域专用原型脚本（4570381 样本）
  cdp_probe.js          旧库抓取（CDP 驱动 Edge，过瑞数 WAF）
  cdp_pub.js            新门户枚举（同上）
  extract_code_glyphs.py   从参考票面提取左上 TMZC 小字 + 星号位图字形
  extract_certno_glyphs.py 从参考票面提取右上证号数字位图字形
  qq_server.py          [可选] NapCat OneBot11 接入
  autostart.ps1         [可选] 开机自启 Edge + 服务
  backup_pack.py        打包脚本

cert/
  42500948.json         申长雨注册证【电子版】备选版式配置（字段坐标、字体、字号；--electronic）
  shenchangyu_2018_paper.json  申长雨2018版【纸质版】默认整证通道（V5.1；partial 样张配置，由整证入口调用）
  ext_template.json     续展证明版式配置
  templates/index.json  签发人模板索引 + 注册证版式版本索引（V0~V7）
  pipelines/index.json  专用/通用出图管线登记（步骤、状态、缺口）
  pipelines/README.md   管线 schema 与软件化用法
  SKILL.md              方法论（坐标怎么量、字重怎么标定）
  REQUEST_TEMPLATE.md   需求模板（要用户提供什么）

assets/
  cert/template.jpg     注册证空白模板 1280×1831
  cert/ext/template.jpg 续展证明空白模板 1586×2245
  cert/ext/samples/     三张真实续展样本（核对用）
  cert/glyphs/          左上 TMZC 小字 + 星号位图字形（metrics/来源记录）
  cert/glyphs_no/       右上证号数字 0-9 位图字形（metrics/来源记录）
  fonts/                AdobeSongStd-Light.otf（数字字形用）

aurabot/
  trademark-cert/index.mjs   Aurabot 插件模块（/证书、/续展）
```

## 接入 Aurabot

模块在 `aurabot/trademark-cert/`，放进 Aurabot 的 modules 目录即可：

```
/证书 42500948     出注册证（自动分派）
/续展 15615867     强制出续展证明
```

> `workdir` 必须指向解压后的根目录，否则脚本找不到 `assets/cert/template.jpg`。

## 详细部署

换机器、配开机自启、故障排查、环境细节，看 **[DEPLOY.md](DEPLOY.md)**。

## 更新日志

每次更新都记录到 **[CHANGELOG.md](CHANGELOG.md)**。

## 注意事项

- 生成的证只用于已核实的商标信息核对，不替代官方证书
- 公开库对个人和小微企业会脱敏（`*******`），这类字段需要人工补全，脚本会打 `!!` 提醒
- 模板按文件下证时间 `printDate` 自动选择；当前注册证索引已登记安青虎至陈福利（安青虎、李建昌、许瑞表、刘俊臣、申长雨、陈福利（代）、陈福利），其中只有申长雨有现成模板；续展证明仍只保留申长雨模板（2019-04-01 ~ 2026-11-01）
- 数据源是公开查询接口，有频率限制；旧库偶发返回空结果（WAF 卡住），重试一次通常就好

## 环境要求

| 项目 | 版本 |
|---|---|
| Python | 3.10+（开发用 3.12） |
| Node.js | 22+ |
| Edge | Windows 自带 |
| 字体 | AdobeSongStd-Light.otf（含在仓库内） |
