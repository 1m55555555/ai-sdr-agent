# AI SDR Agent · 酷家乐电话线索分析工作台

![tests](https://github.com/1m55555555/ai-sdr-agent/actions/workflows/test.yml/badge.svg)

输入电话沟通转写，自动抽取 15 个 CRM 字段，重点解决**企业抬头识别**与**客户意向度判断**，低置信度或证据冲突的记录进入人工审核工作台，审核通过后导出标准 JSON。

- 技术栈：Python 3.12 + FastAPI + SQLite + Vue 3（本地构建）
- 设计文档：[DESIGN.md](DESIGN.md)
- 录屏脚本：[RECORDING_SCRIPT.md](RECORDING_SCRIPT.md)
- 自动化测试：46 项（`pytest`）

## 快速开始

在项目根目录执行（Windows PowerShell）：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q
```

### 方式一：打开演示工作台（含 38 条演示线索）

```powershell
.\start-demo.ps1
```

打开 [工作台](http://127.0.0.1:8765/)，接口文档在 [http://127.0.0.1:8765/docs](http://127.0.0.1:8765/docs)。

演示库使用题目提供的 38 条测试通话（编号 0～37），已用当前 LLM 链路（qwen-plus）重新分析，意向、企业抬头、证据、复核原因均为同一链路结果；工作区位于 `private/demo.sqlite`，发布包位于 `demo/demo.sqlite`。不勾选大模型时走规则模式，结果会不同（例如“木里木外”在规则模式会通过品牌词典自动填为上海木里实业发展有限公司，LLM 模式因候选地区冲突只填口述名称并转核验）。`start-demo.ps1` 在存在 `work/calls` 时自动关联原始音频用于回听，没有音频也能正常使用全部审核功能；原始音频不随源码包分发。

### 方式二：使用空库（规则模式，自行导入）

```powershell
.\start.ps1
```

`start.ps1` 指向本机 Ollama 的 `qwen2.5:3b`，默认只走规则模式（`use_llm=false`）；在界面勾选“大模型”或调用 `/analyze` 时传 `use_llm=true` 才会请求模型。所有功能在规则模式下都可运行。

也可以直接用 uvicorn 启动：

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

### 方式三：接入百炼 Qwen-Plus

```powershell
$env:SDR_LLM_BASE='https://dashscope.aliyuncs.com/compatible-mode/v1'
$env:SDR_MODEL='qwen-plus'
$env:SDR_LLM_KEY=$env:DASHSCOPE_API_KEY
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

对外发送对话前请确认数据允许外发；候选消歧/冷启动也会发送名称、地区、行业和少量证据。

## 环境变量

完整示例见 [`.env.example`](.env.example)。项目未引入 dotenv，`.env` 不会自动加载；请在当前终端手动设置后启动（PowerShell 用 `$env:NAME='value'`，bash 用 `export NAME=value`）。

| 变量 | 必填 | 默认 | 说明 |
|---|---|---|---|
| `SDR_LLM_BASE` | 否 | 空 | 模型服务 OpenAI 兼容地址；与 `SDR_MODEL`、`SDR_LLM_KEY` 同时配置才启用大模型 |
| `SDR_MODEL` | 否 | 空 | 模型名，如 `qwen-plus`、`qwen2.5:3b` |
| `SDR_LLM_KEY` | 否 | 空 | 模型密钥；Ollama 填任意值（如 `ollama`）会自动启用 JSON Schema 输出 |
| `SDR_SCHEMA` | 否 | 空 | 设为 `1` 时强制要求模型按 JSON Schema 输出 |
| `SDR_SEARCH_URL` | 否 | 空 | SearXNG 的 JSON 搜索完整地址；配置后 `use_web=true` 才会联网检索 |
| `SDR_DB` | 否 | `sdr.sqlite` | SQLite 数据库路径；`start-demo.ps1` 会设为 `demo/demo.sqlite` 或 `private/demo.sqlite` |
| `SDR_AUDIO_DIR` | 否 | 空 | 录音目录，仅用于工作台回听；按编号匹配 `[编号]*.mp3` |
| `SDR_BRAND_DICT` | 否 | `1` | 设为 `0` 关闭 `app/brands.json` 品牌词典候选源 |

模型未配置、超时、余额不足或返回异常时自动降级为规则抽取，并在 `review_reasons` 写明原因，接口不会因此失败。

## 复核流程

1. **导入已核实企业（可选）**：`POST /enterprises` 导入本地企业库，相同全称会整体替换。例如虚构记录：
   `{"name":"杭州青松家居有限公司","aliases":["青松家居"],"area":"杭州","industry":"全屋定制","source":"虚构演示"}`。
2. **分析通话**：`POST /analyze`，支持“销售：/客户：”分行文本、无角色文本和每行以秒数开头的 ASR 文本，返回 `id、version、lead、turns、evidence、company、intent、review_reasons`。
3. **进入待审队列**：工作台左侧筛选待审核线索；点开后可查看原文、时间码、证据上下文；点击候选企业可一键填入企业抬头。
4. **人工修正与别名反哺**：修改意向等级时必须同步填写新的意向依据；确认企业全称与地区后，可勾选“将核实过的别名加入企业库”，后续同类简称可自动识别。
5. **批量/归档**：批量审核每次最多 100 条，统一修正会应用到所有选中的待审核记录，任一记录版本冲突（409）则整批回滚；非商机可按“售后分流/无效通话”归档，不进 CRM。
6. **历史与导出**：每次修改保存修改前后快照、原因和时间；只有审核通过且意向为三档之一的记录可以 `GET /leads/{id}/sql` 导出 15 字段 JSON，未通过返回 409。

## 企业抬头识别方案

采用“多源候选 + 证据门槛 + 分层填写”：

- **候选来源**：本地已核实企业库、`app/brands.json`（50 个常见家居/定制/门窗/卫浴/建材品牌主体，别名含 33 个常见同音/形近变体（人工整理），来源为公开资料，未逐一工商核验）、通话原文完整全称、规则/模型提及、可选 SearXNG 检索（默认关闭）、模型冷启动候选（只作建议）。
- **规则提及**：支持“留了/填过/名称/合同是”等句式，以及通用“读出名称/问名称 → 客户回答、重复名称或肯定（如‘对对对’）”结构。
- **分层填写**：
  - A 全称确认：可信来源 + 精确命中 + 分数/分差门槛 + 客户确认 → 填企业全称；
  - B 口述名称：无可信全称，但只有唯一明确提及、无否认/多主体/歧义 → 填规范化简称或品牌，并标记“企业抬头为口述名称，工商全称未核验”；
  - C 冲突/否认/注销/歧义 → 留空并转人工。
- **评测（38 条，AI 预标注口径，非官方准确率）**：提及命中 23/24、精确 23/23；企业抬头填写 16/24（全称 5 + 口述简称 11）全部正确；候选召回@3 12/21；Top1 全称 4/5；误填 0。
- **同音/形近变体**：品牌别名补充 33 个常见错字写法（如“木礼木外/欧牌/三颗树”），并过滤“顾家乐”等销售方误听；合成 12 个同音错字 12/12 可还原全称。
- **局限**：未接付费工商接口，不含全国企业库；地方中小公司/加盟商/未收录错字仍依赖候选与人工；预标注是 AI 辅助初标。

## 意向识别方案

- 主流程：大模型综合判级（high / medium / low / service / unknown），输出等级、理由和客户原话 `quotes`；服务端校验引文能否在原文定位、是否来自销售或简单附和、是否与拒绝信号冲突；无有效引文则置空转人工。
- 降级：规则模式或模型异常时使用六维评分卡（需求、时间、主动行为、付费、决策、匹配 + 负向扣分），按 35/70 分降级判级。
- 评测（38 条，AI 初标口径，非官方准确率）：整体 32/38 = 84.2%，三分类 25/31 = 80.6%，售后 2/2，不明 5/5；38 条全部转人工复核，置信度为启发式分值，未校准。
- 实验验证：低意向硬信号兜底、3 次采样投票、二次证据复核、Prompt 改写、结构化评分卡抽取均未超过当前冻结 Prompt，因此保持 Prompt 冻结，不再在 38 条上继续调参；离线实验记录保存在私有目录，不随源码包分发。
- 其他已验证结论：高置信自动通过暂不安全（严格口径仅 1/38 且意向有误）；电话/地址第二字段暂无可用数据；结果标签细分列为工作台后续优化（详见 `DESIGN.md` 第 10 节）。

## 可选检索

设置 `SDR_SEARCH_URL` 为支持 JSON 的 SearXNG `/search` 完整地址后，`use_web=true` 才会检索；最多 3 组查询词，仅取结果标题中的公司候选，网络结果不会直接写入企业抬头。

## 目录结构

```text
app/
  main.py        FastAPI 接口、SQLite、审核/批量/归档/历史/导出
  workflow.py    分段 → 抽取 → 校验 → 企业识别 → 意向判级 → 复核
  extract.py     规则抽取、通用读出结构、Prompt、模型 JSON 校验
  company.py     品牌词典、候选排序、确认门槛、冷启动候选、名称清洗
  intent.py      引文定位、字段校验、售后分流、语义判级校验
  models.py      Call / Turn / Fact / Judgment / Lead / Enterprise / Review
  brands.json    50 条品牌 → 企业主体映射（120 个名称/别名，含同音、形近变体）
  speaker.py     可选文本角色推断（默认关闭）
web/             Vue 3 审核工作台源码与 dist 构建产物
tests/           46 项 pytest 测试
start.ps1        普通启动（本地 Ollama，默认规则模式）
start-demo.ps1   演示库启动（private/demo.sqlite；发布包为 demo/demo.sqlite）
DESIGN.md        设计文档（架构、Prompt、两个难点、审核工具、评测与局限）
RECORDING_SCRIPT.md 录屏讲解脚本
```

## 数据与隐私

- 38 条通话为题目提供的测试数据：发布包包含刷新后的演示库 `demo/demo.sqlite` 用于本地演示，不包含原始音频和私有评测文件；对外只报告汇总指标，不展示原始录音、个人手机号和评测明细。
- 本工具无登录和权限控制，只绑定 `127.0.0.1`，请勿直接公开端口或数据库。
- 真实工商全称、手机号、联系人等字段在无可靠证据时保持为空，由人工审核确认。
