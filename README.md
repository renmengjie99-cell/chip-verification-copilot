# Chip Verification Copilot

> 芯片验证日志根因分析 Copilot：选择或上传一份 UVM 仿真日志，自动完成「解析日志 → 检索相似历史案例 → LLM 根因分析 → 人工确认 → 创建工单」的完整闭环；**人工批准前绝不建单**。

[![▶ 观看 1 分钟演示视频](screenshots/demo-poster.jpg)](https://renmengjie99-cell.github.io/chip-verification-copilot/)

▶ **在线播放**：[演示视频播放页](https://renmengjie99-cell.github.io/chip-verification-copilot/)（点击封面直接播放 · 57.7 秒 · 真实模式实录 · 全程 1× 未剪模型等待） · [GIF 预览](screenshots/demo.gif)

`Python 3.11+` · `FastAPI` · `LangGraph` · `DeepSeek` · `scikit-learn` · `MCP` · `MIT`

---

## 功能特性

- **可视 Web 控制台**：原生 HTML/CSS/JS 单页，由 FastAPI 直接托管（零 Node 构建、离线可用），支持样例日志选择、`.log` 上传（≤1MB）、步骤条、报告卡片、审批确认弹窗、日志原文抽屉、复制 Markdown 报告、刷新恢复。
- **HITL 人工审批**：LangGraph `interrupt` 让流程停在 `awaiting_review`，只有点击「批准并创建工单」才生成工单号；拒绝或仅返回报告不建单；重复决策返回 409。
- **状态持久化**：默认 `SqliteSaver` 存档 + JSON 运行记录，刷新页面或重启服务后仍可继续审批。
- **RAG 相似案例检索**：TF-IDF 余弦相似度召回 Top-3 历史失败案例，作为 LLM 根因分析的参考。
- **结构化根因报告**：失败类型、根因候选（按置信度排序 + 日志证据）、建议修复方向、建议补充测试、是否需要人工复核。
- **零 Key 演示模式**：未配置 `DEEPSEEK_API_KEY` 或 `DEMO_MODE=1` 时，回放 `data/demo_reports.json` 中 10 份预置报告，页面、审批、拒绝、上传全部可走通（不调用模型）。
- **模型输出兜底**：结构化输出失败重试 1 次，仍失败返回 `failure_type=unknown`、`needs_human_review=true` 的兜底报告并提示人工复核，而不是 500。
- **MCP + Claude Code Skill**：把日志 triage、历史案例检索、建单三个能力暴露为 MCP 工具；Skill 规定未经用户明确同意不得调用 `create_ticket`。
- **可复现评测**：全量 10 条评测与检索评测脚本，结果落盘为 JSON / Markdown；22 个自动化测试覆盖解析、检索、HITL 图路径、SQLite 重启恢复、API、报告与 Web 托管。

---

## 界面截图

| 首页 | 分析报告 | 审批确认 |
| :---: | :---: | :---: |
| ![home](screenshots/01-home.png) | ![report](screenshots/02-report.png) | ![confirm](screenshots/04-confirm-modal.png) |
| **已创建工单** | **已拒绝（未建单）** | **日志原文抽屉** |
| ![approved](screenshots/05-approved.png) | ![rejected](screenshots/06-rejected.png) | ![log](screenshots/03-log-drawer.png) |

### 演示视频

- 在线播放（GitHub Pages）：<https://renmengjie99-cell.github.io/chip-verification-copilot/>（GitHub 文件页不预览较大的二进制文件，因此用 Pages 播放页承载 HTML5 播放器）
- 文件：`screenshots/demo.mp4`（1440×900，H.264 High / yuv420p，30fps，57.7 秒，约 5MB），封面图 `screenshots/demo-poster.jpg`
- 内容：封面 → 首页与样例选择 → 真实模式分析 `burst_mismatch_00.log` → 根因报告与日志抽屉 → 确认弹窗 → 批准创建工单 `TCK-1001` → 分析 `data_mismatch_01.log` → 仅返回报告（拒绝不建单）→ 刷新页面状态自动恢复 → 结尾总结
- 说明：真实模式实录（DeepSeek），全程 1× 速度保留约 4–5 秒模型等待；日志、历史案例与评测数据均为合成数据，工单号为 mock

---

## 架构

```mermaid
flowchart LR
    subgraph Client["浏览器 / 外部调用方"]
        UI["Web 控制台<br/>web/index.html + app.js"]
        MCPC["MCP Client<br/>Claude Code / Skill"]
        CLI["CLI / 评测脚本"]
    end

    subgraph Server["FastAPI 后端"]
        API["app/main.py<br/>/api/config /api/samples /api/triage …"]
        SVC["app/service.py<br/>start_triage / resume_triage"]
        STORE["run_store.py<br/>data/runs.json"]
        GRAPH["LangGraph<br/>parse → retrieve → analyze → review → ticket"]
        CP[("SqliteSaver<br/>data/checkpoints.db")]
        AN["analyzer.py<br/>DeepSeek 结构化输出"]
        RET["retrieval.py<br/>TF-IDF Top-3"]
        FIX["data/demo_reports.json<br/>Demo 回放"]
    end

    UI -->|"REST"| API --> SVC
    MCPC --> SVC
    CLI --> SVC
    SVC --> STORE
    SVC --> GRAPH
    GRAPH --> CP
    GRAPH --> RET
    GRAPH --> AN
    SVC -.->|"DEMO_MODE=1 或无 Key"| FIX
```

**LangGraph 节点与 HITL 流程**：

1. `parse`：解析日志，抽取 `UVM_ERROR` / `UVM_FATAL` 等错误事件并拼成查询；
2. `retrieve`：TF-IDF 检索 Top-3 相似历史案例；
3. `analyze`：调用 `deepseek-chat` 结构化输出 `TriageReport`；
4. `review`：调用 `interrupt()` 暂停，返回报告并等待人工决策；
5. `ticket`：批准 → 生成工单号（MVP 为 mock `TCK-1001`）；拒绝 → `ticket_id = null`。

`POST /api/triage` 只执行到 `review` 前并返回 `status=awaiting_review`；`POST /api/triage/{run_id}/decision` 用 `Command(resume={"approved", "comment"})` 恢复图。更多设计见 [docs/architecture.md](docs/architecture.md)。

---

## 快速开始

### 方式一：Docker 一键演示（无需 API Key）

```bash
docker compose up --build
# 打开 http://localhost:8000
```

默认 `DEMO_MODE=1`，零配置进入演示模式，可点击样例日志或上传 `.log` 体验完整流程。

### 方式二：真实模式（Docker）

```bash
cp .env.example .env
# 编辑 .env：填写 DEEPSEEK_API_KEY=sk-xxxx，并设置 DEMO_MODE=0
docker compose up --build
```

### 方式三：本地运行

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env   # 演示模式可留空 Key；真实模式填 DEEPSEEK_API_KEY 并设 DEMO_MODE=0
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 `http://127.0.0.1:8000`。

> 没有填写 `DEEPSEEK_API_KEY` 时自动进入演示模式（回放 `data/demo_reports.json`）；页面右上角会显示「演示模式 / 真实模式」徽标。
> 说明：Docker 相关文件按标准写法提供，但作者本机未安装 Docker，未实际执行 `docker compose up`；本地 venv 启动、测试与评测均已实测。

### 环境变量

| 变量 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `DEEPSEEK_API_KEY` | 空 | DeepSeek Key；为空时自动进入演示模式 |
| `LLM_MODEL` | `deepseek-chat` | 模型名 |
| `DEMO_MODE` | `0` | 设为 `1` 强制演示模式；无 Key 时自动为演示模式 |
| `DEMO_DELAY_SECONDS` | `0.9` | 演示模式模拟的分析耗时（秒） |
| `CHECKPOINTER` | `sqlite` | `sqlite`（重启可恢复）或 `memory` |
| `MAX_UPLOAD_BYTES` | `1048576` | 上传 `.log` 大小上限（默认 1MB） |
| `CORS_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | 允许的跨域来源 |

---

## API

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/health` | 健康检查：`status` / `demo_mode` / `model` |
| `GET` | `/api/config` | 前端配置：`demo_mode` / `model` |
| `GET` | `/api/samples` | 样例日志列表（id、文件名、大小；不返回 ground truth） |
| `GET` | `/api/samples/{id}` | 样例日志原文（供「查看日志」抽屉） |
| `POST` | `/api/triage` | 开始分析：JSON `{"sample_id": "..."}` 或 multipart 上传 `.log`；返回报告并停在 `awaiting_review` |
| `POST` | `/api/triage/{run_id}/decision` | 人工决策：`{"approved": true/false, "comment": ""}`；批准才返回 `ticket_id` |
| `GET` | `/api/triage/{run_id}` | 读取当前状态 / 报告（刷新恢复） |
| `GET` | `/api/history?query=&k=3` | 检索相似历史案例（TF-IDF 分数） |

完整请求/响应示例与错误码见 [docs/api.md](docs/api.md)。

```bash
# 1) 开始分析（停在待审批）
curl -X POST http://localhost:8000/api/triage \
  -H "Content-Type: application/json" \
  -d '{"sample_id":"burst_mismatch_00.log"}'

# 2) 批准建单 / 拒绝不建单
curl -X POST http://localhost:8000/api/triage/<run_id>/decision \
  -H "Content-Type: application/json" \
  -d '{"approved":true,"comment":"确认建单"}'
```

---

## 测试与评测

```bash
pytest -q                              # 22 passed（无需 Key，自动演示模式）
python -m scripts.evaluate             # 真实模型全量评测（需 DEEPSEEK_API_KEY）
python -m scripts.evaluate_retrieval   # TF-IDF 检索评测
```

### 评测结果（真实 `deepseek-chat`）

> ⚠️ **数据说明**：评测使用 `data/logs/` 下的 **10 条合成日志**（5 类失败 × 2，由 `scripts/make_fake_data.py` 生成）与 10 条合成历史案例，**不是真实芯片项目日志**。这些数字只说明链路有效、结果可复现，不代表真实场景泛化能力（详见下方「设计取舍与已知局限」）。

| 指标 | 结果 | 说明 |
| :--- | :--- | :--- |
| 失败类型准确率 | **10/10 = 100%** | 预测 `failure_type` 与标注一致（两次运行均为 10/10） |
| 根因关键词命中率 | **10/10 = 100%** | 任一候选（原因 + 证据）含任一标注关键词 |
| Top-1 根因关键词命中率 | **10/10 = 100%** | 仅看第一条根因候选（更严格口径） |
| JSON/Schema 合法率 | **10/10 = 100%** | 结构化输出可解析且非兜底报告 |
| 平均耗时 | **2.65s**（复跑 2.55s） | 单条端到端：解析 → 检索 → 模型 → 拒绝建单；首次运行含冷启动 |
| 检索 Recall@3 | **10/10 = 100%** | TF-IDF Top-3 中包含同类历史案例 |
| 检索 Top-1 命中率 | **10/10 = 100%** | 第 1 条即为同类案例 |
| 检索耗时 | **约 1ms** | 仅 TF-IDF 检索（0.99ms / 1.53ms 两次） |

- 全量评测报告：[data/eval/summary.md](data/eval/summary.md)、原始结果 [data/eval/results.json](data/eval/results.json)
- 检索评测报告：[data/eval/retrieval_summary.md](data/eval/retrieval_summary.md)、原始结果 [data/eval/retrieval_results.json](data/eval/retrieval_results.json)
- 按失败类型拆解：`burst_mismatch` / `data_mismatch` / `timeout` / `reset_race` / `compile_error` 各 2 条，类型、关键词、Top-1 全部正确

---

## MCP 与 Claude Code Skill

项目内置 MCP Server（`mcp_server/server.py`，`FastMCP("chip-verification-copilot")`）与 Skill（`.claude/skills/chip-log-triage/SKILL.md`）：

| MCP 工具 | 作用 |
| :--- | :--- |
| `triage_log(path)` | 分析服务器上的日志，返回结构化报告（自动拒绝建单） |
| `search_similar_cases(query, k=3)` | 检索相似历史失败案例 |
| `create_ticket(summary)` | 创建工单（mock）；**只有用户明确确认后才能调用** |

配置方式：复制 `.mcp.json.example` 为 `.mcp.json`，把 `command` 改成你本机项目 venv 的 Python 路径、把 `PYTHONPATH` 改成项目根目录，重启 Claude Code 即可看到 `chip-copilot` 工具。详细步骤与安全约定见 [docs/mcp.md](docs/mcp.md)。

---

## 项目结构

```text
chip-verification-copilot/
├── app/
│   ├── main.py              # FastAPI 入口：REST API + web/ 静态托管
│   ├── api_models.py        # 请求模型（DecisionRequest 等）
│   ├── config.py            # 环境变量与路径配置
│   ├── service.py           # start_triage / resume_triage / get_triage / history
│   ├── run_store.py         # run_id → 报告/状态/工单 的 JSON 持久化
│   ├── graph.py             # LangGraph：parse → retrieve → analyze → review → ticket
│   ├── analyzer.py          # DeepSeek 结构化输出：懒初始化 + 重试 + 兜底
│   ├── log_parser.py        # UVM 日志解析
│   ├── retrieval.py         # TF-IDF 相似历史案例检索
│   ├── models.py            # LogEvent / RootCause / TriageReport
│   ├── report.py            # Markdown 报告格式化
│   └── batch_graph.py       # 批量并行分析（LangGraph Send）
├── web/                     # 原生 HTML / CSS / JS 控制台（无构建）
│   ├── index.html
│   ├── styles.css
│   ├── app.js
│   └── favicon.svg
├── mcp_server/server.py     # MCP Server（FastMCP）
├── scripts/
│   ├── make_fake_data.py    # 生成合成日志 / 历史案例 / ground truth
│   ├── make_demo_reports.py # 生成 data/demo_reports.json（需 Key）
│   ├── evaluate.py          # 全量评测（类型 / 关键词 / Top-1 / Schema / 耗时）
│   ├── evaluate_retrieval.py# 检索评测（Recall@3 / Top-1 / 耗时）
│   ├── run_demo.py / triage.py
├── data/
│   ├── logs/                # 10 份合成 UVM 日志
│   ├── history.jsonl        # 10 条合成历史案例
│   ├── demo_reports.json    # Demo 模式预置报告（由真实模型分析生成）
│   └── eval/                # ground_truth、results.json、summary.md 等
├── tests/                   # pytest（22 条）
├── docs/                    # architecture / api / mcp / demo-script
├── screenshots/             # 截图、demo.gif、demo.mp4 与视频封面
├── .claude/skills/chip-log-triage/SKILL.md
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── .mcp.json.example
└── LICENSE
```

---

## 设计取舍与已知局限

- **数据为合成日志**：10 条日志与 10 条历史案例均由脚本生成，失败类型与关键词高度对应；全量评测 100% 属于同分布小样本结果，不能直接外推到真实芯片验证日志。Roadmap 第一项即接入真实日志 / 覆盖率报告。
- **关键词指标偏宽松**：现行口径只要任一候选包含关键词即算命中，因此额外报告了更严格的 Top-1 口径；更理想的评价是人工标注的根因语义相似度。
- **TF-IDF 检索较简单**：历史案例只有 10 条时 Top-3 很容易命中；案例增多后可替换 BM25 / 向量混合检索。
- **工单号为 mock**：批准后固定返回 `TCK-1001`，未接入真实工单系统；`create_ticket` MCP 工具用摘要哈希生成 mock 号。
- **单机演示规模**：`run_store` 是进程内锁 + JSON 文件，Checkpointer 是本地 SQLite；多实例部署需换 PostgreSQL / Redis 等共享存储，并补充鉴权与限流。
- **步骤条为前端模拟**：P0 采用前端定时动画推进步骤，没有实现 SSE 真实节点事件流。
- **刷新恢复范围**：只恢复 `localStorage` 中记录的最近一次 run；上传日志的原文只保存在页面内存中，刷新后无法再次打开（样例日志随时可取）。
- **Docker 未本机验证**：作者本机没有 Docker 环境，`Dockerfile` 与 `docker-compose.yml` 按标准写法提供但未实际执行；本地 venv 启动、测试与评测均已实测通过。
- **Demo 报告为预置回放**：`data/demo_reports.json` 是真实模型对合成日志一次分析的固化结果（`scripts/make_demo_reports.py` 生成），不代表实时推理。

---

## Roadmap

- [ ] 接入真实 UVM 仿真日志与覆盖率报告格式
- [ ] 扩充历史案例库，尝试 BM25 / 向量混合检索并重新评测
- [ ] 引入人工标注的根因语义评价，替代纯关键词命中
- [ ] 接入真实工单系统（Jira / 内部平台 webhook）替换 mock `TCK-1001`
- [ ] SSE 推送真实节点进度；多会话历史列表
- [ ] 可选鉴权、限流与 PostgreSQL 持久化

---

## License

[MIT](LICENSE)
