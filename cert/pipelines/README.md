# 出图管线注册表（软件化过渡层）

`index.json` 是软件化前的能力清单和/或管线描述，不是自动执行器。当前存在三类条目：

1. **通用配置管线**（`status: available`）：`cert_from_regno.py` → `cert_templates.resolve_format()` → `cert_gen.build()`。适合已登记的完整模板配置。
2. **专用原型管线**（`status: prototype`）：包括许瑞表 V2 旧版（4570381 样本，由 `tools/replace_xu2011_*.py` 串联，`cert/xu_ruibiao_2011.json` 只覆盖区域一/二并标记 `generation_scope=partial`），以及申长雨2018版**纸质版整证默认通道**（V5.1 注册证；`cert/shenchangyu_2018_paper.json` + `tools/build_shen2018_paper_full.py`，区域1+3+5+6+7+8+9+10+14，31629863 样本；`cert_from_regno.py` 匹配申长雨 V5.1 时默认调用并提示电子版备选 `cert/42500948.json` / `--electronic`；纸质版缺字失败时回退电子版并提示；区域14二维码固定槽位 pos=(215,3082)、294×294，内容按电子版 URL 规则与旧库 fileBarcode 生成并解码验证）。
3. **占位条目**（`status: placeholder`）：仅有文档类型与用途说明，无配置、无步骤，不参与出图；当前为`商标变更证明`（`doc_type=change`）。

## 字段约定

| 字段 | 说明 |
|---|---|
| `id` | 管线唯一标识 |
| `doc_type` | `registration`、`renewal` 或 `change`（商标变更证明占位） |
| `version_ids` | 对应版式版本 ID；续展第3版为 `renewal_v3`，占位条目为空 |
| `config` | 主配置路径；如果管线还有脚本步骤，步骤内另列；占位条目为 `null` |
| `generation_scope` | `full` 可直接走通用入口；`partial` 必须由专用管线补全；占位条目为 `null` |
| `status` | `available`（当前可自动调用）/ `prototype`（样本化未参数化）/ `placeholder`（仅占位）/ `planned`（预留） |
| `parameterized` | 是否已能接收任意注册号/日期并自动选择输入 |
| `entrypoint` | 可执行入口；原型没有入口时为 `null` |
| `steps` | 步骤清单；`kind` 目前为 `generic_config` 或 `python_script` |
| `gaps` | 软件发布前必须解决的缺口 |

## 软件化时怎么用

- `tools/cert_status.py` 会读取本文件并核对脚本、配置是否存在，输出当前能力矩阵。
- 以后新增自动执行器时，应先扩展本 schema（例如 `parameters`、`requires`、`outputs`），再让执行器只依赖 schema，不直接把路径散落在 GUI 里。
- 4570381 原型的步骤顺序只作为样本配方记录；不要把它当通用模板直接接入 `cert_from_regno.py`。
