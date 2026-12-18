# Chip Verification Copilot

> 芯片验证日志根因分析 Copilot：选择或上传一份 UVM 仿真日志，自动完成「解析日志 → 检索相似历史案例 → LLM 根因分析 → 人工确认 → 创建工单」的完整闭环；**人工批准前绝不建单**。
>
> 一条完整闭环：日志输入 → 解析错误事件 → TF-IDF 相似案例检索 → DeepSeek 结构化根因报告 → LangGraph `interrupt` 人工审批 → 批准建单 / 拒绝不建单 → 状态持久化与刷新恢复；无 Key 时自动降级为可完整演示的 Demo 回放。

[![▶ 观看 1 分钟演示视频](screenshots/demo-poster.jpg)](https://renmengjie99-cell.github.io/chip-verification-copilot/)

▶ **在线播放**：[演示视频播放页](https://renmengjie99-cell.github.io/chip-verification-copilot/)（点击封面直接播放 · 57.7 秒 · 真实模式实录 · 全程 1× 未剪模型等待） · [GIF 预览](screenshots/demo.gif)

`Python 3.11+` · `FastAPI` · `LangGraph` · `DeepSeek` · `Pydantic` · `scikit-learn` · `SQLite` · `MCP` · `MIT`

---

## 项目闭环

```mermaid
flowchart LR
    subgraph Client["调用方"]
        UI["Web 控制台<br/>web/index.html + app.js"]
        MCPC["MCP Client<br/>Claude Code + Skill"]
        CLI["CLI / 评测脚本"]
    end

    subgraph Server["FastAPI 后端（闭环核心）"]
        API["接入层 app/main.py<br/>校验上传 · REST API · 静态托管"]
        SVC["业务编排 app/service.py<br/>start_triage / resume_triage / get_triage"]
        STORE[("run_store.py<br/>data/runs.json")]
        GRAPH["LangGraph 状态机<br/>parse → retrieve → analyze → review → ticket"]
        CP[("SqliteSaver<br/>data/checkpoints.db")]
        PARSE["log_parser.py<br/>UVM 日志解析"]
        RET["retrieval.py<br/>TF-IDF Top-3"]
        AN["analyzer.py<br/>DeepSeek 结构化输出 + 重试/兜底"]
        FIX["data/demo_reports.json<br/>Demo 回放"]
    end

    UI -->|"POST /api/triage"| API --> SVC
    MCPC --> SVC
    CLI --> SVC
    SVC --> STORE
    SVC --> GRAPH
    GRAPH --> CP
    GRAPH --> PARSE
    GRAPH --> RET
    GRAPH --> AN
    SVC -.->|"DEMO_MODE=1 或无 Key"| FIX
    UI -->|"POST /api/triage/{run_id}/decision"| API
    UI -->|"GET /api/triage/{run_id}"| API
```

| 闭环环节 | 发生了什么 | 关键实现 |
| :--- | :--- | :--- |
| **1. 输入** | 选择样例日志或上传 `.log` 文件（≤1MB），后端解析 UVM 事件 | `POST /api/triage` 支持 JSON `sample_id` 或 multipart `file`；`log_parser.py` 抽取时间戳、级别、组件、tag、仿真时间、消息 |
| **2. 检索** | 用错误事件原文拼查询，召回 Top-3 相似历史失败案例 | `retrieval.py`：TF-IDF（1–2 gram）+ 余弦相似度，返回案例与相似度分数 |
| **3. 分析** | 把错误日志与历史案例交给 DeepSeek，生成结构化根因报告 | `analyzer.py`：`with_structured_output(TriageReport)`；失败重试 1 次，仍失败返回 `unknown` 兜底报告并标记 `needs_human_review=true` |
| **4. 人工审批（HITL）** | 图执行到 `review` 节点调用 `interrupt()` 暂停，返回 `status=awaiting_review` 和报告，**此时不建单** | `graph.py` 的 `interrupt({...})` + `service.start_triage()`；`POST /api/triage` 永远停在审批点 |
| **5. 决策与建单** | 批准 → 生成工单号（MVP 为 mock `TCK-1001`）；拒绝/仅返回报告 → `ticket_id=null` | `POST /api/triage/{run_id}/decision` → `Command(resume={"approved", "comment"})` 恢复图；重复决策返回 409 |
| **6. 持久化与恢复** | 运行记录、报告、状态、工单落盘；刷新页面或重启服务后可继续查看/审批 | `run_store.py`（线程锁 + 原子替换写 `data/runs.json`）+ LangGraph `SqliteSaver`（`data/checkpoints.db`） |
| **7. 复用与验证** | 同一套 `service` 能力暴露为 MCP 工具 / CLI / 批量图；评测脚本验证类型、根因、Schema 与耗时 | `mcp_server/server.py`、`batch_graph.py`（`Send` 并行）、`scripts/evaluate.py`、`scripts/evaluate_retrieval.py`、22 个自动化测试 |

**闭环的关键约束**：

- `start` 与 `resume` 严格分离：`POST /api/triage` 只执行到 `review` 前并停在 `awaiting_review`，**不会自动恢复图，也不会自动建单**；
- 只有 `approved=true` 才返回 `ticket_id`；`approved=false` 强制 `ticket_id=null`；
- 对不存在的 `run_id` 返回 404，对已决策的 `run_id` 返回 409，避免重复建单；
- 刷新页面通过 `localStorage` 保存的 `run_id` 调用 `GET /api/triage/{run_id}` 恢复状态；重启服务后 `SqliteSaver` 仍能按 `thread_id` 恢复中断的图状态。

---

## 后端设计（核心）

后端是一个 **FastAPI + LangGraph HITL 状态机 + SQLite/JSON 持久化** 的有状态服务，重点解决“分析到报告后停得住、人工决策后接得上、异常/无 Key 时可降级、接口可被 Web / MCP / CLI 复用”。

### 分层与模块职责

| 层次 | 模块 | 职责与实现要点 |
| :--- | :--- | :--- |
| **接入层** | `app/main.py`、`app/api_models.py` | FastAPI 路由、CORS、上传校验（仅 `.log`、非空、≤`MAX_UPLOAD_BYTES`）、JSON/multipart 双入口、样例日志读取与路径穿越防护、静态 Web 控制台托管；阻塞的图调用通过 `asyncio.to_thread` 放入线程池 |
| **业务编排层** | `app/service.py` | 核心用例：`start_triage()` 开始并停在审批点、`resume_triage()` 按决策恢复、`get_triage()` 查询、`search_history()` 检索、`triage_log_file()` CLI/测试薄封装；统一管理 run 状态与错误类型（`RunNotFoundError` / `AlreadyDecidedError` / `LogNotFoundError`） |
| **工作流层** | `app/graph.py` | LangGraph `StateGraph(TriageState)`：`parse → retrieve → analyze → review → ticket`；`review` 节点调用 `interrupt()` 暂停并等待 `Command(resume=...)`；`ticket` 节点按是否批准生成工单号或 `None` |
| **分析层** | `app/analyzer.py`、`app/models.py`、`app/report.py` | Pydantic 模型 `LogEvent / RootCause / TriageReport`；DeepSeek 懒初始化 + 结构化输出；失败重试 1 次，再失败返回兜底报告；`report.py` 把结构化报告渲染成 Markdown |
| **解析与检索层** | `app/log_parser.py`、`app/retrieval.py` | 正则解析 UVM 日志行（时间戳 / 级别 / `@ sim_time` / 组件 / `[tag]` / 消息），筛选 `UVM_ERROR / UVM_FATAL / ERROR / FATAL` 作为检索查询；`HistoryRetriever` 用 TF-IDF（`ngram_range=(1,2)`，token 规则 `[A-Za-z0-9_./:-]+`）与余弦相似度返回 Top-3 案例及分数 |
| **持久化层** | `app/run_store.py`、LangGraph `SqliteSaver` | `runs.json` 保存 `run_id / thread_id / log_name / log_path / status / report / markdown / similar_cases / ticket_id / approved / comment / demo_mode / created_at / decided_at`，线程锁 + 临时文件原子替换写；图状态由 `SqliteSaver` 写入 `data/checkpoints.db`（可配 `CHECKPOINTER=memory`）；启动时均懒初始化 |
| **配置层** | `app/config.py` | `.env` / 环境变量：`DEEPSEEK_API_KEY`、`LLM_MODEL`、`DEMO_MODE`、`DEMO_DELAY_SECONDS`、`CHECKPOINTER`、`MAX_UPLOAD_BYTES`、`CORS_ORIGINS`；无 Key 时自动进入 Demo 模式 |
| **复用层** | `mcp_server/server.py`、`app/batch_graph.py`、`scripts/triage.py` | MCP 工具（`triage_log` / `search_similar_cases` / `create_ticket`）复用 `service`；`batch_graph.py` 演示用 LangGraph `Send` 并行分发多份日志；`scripts/triage.py` 提供命令行入口 |

### 一次完整请求的生命周期

```text
阶段 A：开始分析（只到审批点）
① 调用方：POST /api/triage
   - JSON {"sample_id": "..."}，或 multipart file（.log，≤ MAX_UPLOAD_BYTES）
   - main.py 校验：sample_id 拒绝 "/"、"\\"、".."；上传文件仅允许 .log、非空、≤1MB，落盘为 data/uploads/<uuid>.log
② service.start_triage()
   - 生成 run_id = run_<12位hex>、thread_id = uuid4()
   - 真实模式：graph.invoke({"log_path": ...}, {"configurable": {"thread_id": thread_id}})
       parse      → 解析日志事件，筛选 error 事件拼 query
       retrieve   → TF-IDF 检索 Top-3 相似历史案例
       analyze    → DeepSeek 结构化输出 TriageReport（失败重试 1 次，仍失败兜底）
       review     → interrupt({question, report, summary}) 暂停
       （ticket 节点尚未执行）
   - Demo 模式：不调用模型，按文件名/关键词匹配 data/demo_reports.json，用同一套 TF-IDF 计算 similar_cases
③ run_store.create_run(status="awaiting_review", ticket_id=None, ...)
④ 返回：{run_id, status, report, markdown, similar_cases, approval_prompt}
   —— 人工批准前绝不建单

阶段 B：人工决策（恢复图）
⑤ 调用方：POST /api/triage/{run_id}/decision  {"approved": true/false, "comment": "..."}
   - service.resume_triage()
   - 校验：run_id 不存在 → 404；status != awaiting_review → 409
   - 真实模式：graph.invoke(Command(resume={"approved", "comment"}), thread_id)
       review → ticket：approved 为真则 ticket_id="TCK-1001"，否则 None
   - Demo 模式：approved 为真返回 "TCK-1001"，否则 None
   - run_store.update_run(status="approved"/"rejected", approved, ticket_id, comment, decided_at)
⑥ 返回：{run_id, status, approved, ticket_id, comment}

阶段 C：查询与恢复
⑦ 刷新页面：GET /api/triage/{run_id} → 从 runs.json 读取完整记录
⑧ 重启服务：SqliteSaver 中仍保存该 thread_id 的 interrupt 状态，可继续 resume
```

### 关键后端机制

**1）HITL 状态机：中断、恢复与幂等**

- `TriageState` 字段：`log_path`、`events`、`query`、`similar_cases`、`report`、`approved`、`comment`、`ticket_id`；
- `review` 节点用 `interrupt({...})` 暂停，返回值只包含报告中关键字段与问题；恢复时 `service` 使用 `Command(resume={"approved": approved, "comment": comment})`；
- `POST /api/triage` 与 `decision` 分离，符合“高风险动作必须人工确认”的人机协同模式；
- 决策接口检查 `status != awaiting_review` 返回 409，天然防止重复建单；
- `ticket` 节点集中处理工单逻辑，未来接入 Jira / 内部 webhook 只需替换这一处。

**2）状态持久化与重启恢复**

- 两层存储职责分离：
  - `runs.json` 面向前端展示与审计：报告、状态、决策、评论、时间戳、相似案例；
  - `checkpoints.db`（LangGraph `SqliteSaver`）面向图恢复：保存 `thread_id` 对应的中断状态；
- `run_store` 使用全局线程锁 + 写临时文件再 `replace()` 原子替换，避免并发写坏 JSON；
- `service.get_graph()` / `_get_checkpointer()` 懒初始化，测试可通过 `reset_runtime()` 关闭连接模拟进程重启；
- `CHECKPOINTER=sqlite`（默认）支持重启恢复，`CHECKPOINTER=memory` 用于测试或单进程临时模式。

**3）模型调用：结构化输出 + 重试 + 兜底**

- `TriageReport` 用 Pydantic 定义：`test_name`、`failure_type`（`burst_mismatch / data_mismatch / timeout / reset_race / compile_error / unknown`）、`root_causes`（`cause / evidence / confidence`，按可能性从高到低）、`suggested_fix`、`missing_tests`、`needs_human_review`；
- Prompt 明确约束：只根据给定证据推断、不编造日志中不存在的信息、最多 3 条根因、每条必须引用日志证据、证据不足时 `needs_human_review=true`；
- `analyzer.get_structured_llm()` 懒初始化并缓存 `with_structured_output(TriageReport)`；
- 网络/解析失败重试 1 次；仍失败返回兜底报告（`failure_type="unknown"`、`confidence=0`、`needs_human_review=true`），流程继续走到人工审批，**不返回 500**；
- Prompt 中把相似历史案例的 `error_code / component / message / root_cause / fix` 拼成上下文，实现 RAG 式的经验复用。

**4）Demo 模式与无 Key 降级**

- `DEMO_MODE=1` 或未配置 `DEEPSEEK_API_KEY` 时自动进入演示模式；
- `start_triage` 不创建图、不调用模型：按日志文件名在 `data/demo_reports.json` 中精确匹配；上传文件按文件名/日志关键词映射到 `burst / timeout / reset / mismatch / syntax / compile`；仍无匹配则回退第一条 fixture；
- 相似案例仍由同一套 TF-IDF 计算，审批规则与真实模式完全一致（批准 `TCK-1001`、拒绝 `null`）；
- 接口层在 Demo 模式下 `await asyncio.sleep(DEMO_DELAY_SECONDS)` 模拟分析耗时（默认 0.9s，测试置 0）；
- `data/demo_reports.json` 是真实 `deepseek-chat` 对 10 份合成日志各分析一次后的固化结果（`scripts/make_demo_reports.py` 生成），不含任何 Key。

**5）接口校验、错误码与并发**

| 校验 / 错误场景 | 处理 |
| :--- | :--- |
| `sample_id` 含 `/`、`\`、`..` 或不是 `.log` | 404 / 校验失败，防止路径穿越 |
| multipart 缺少 `file`、非 `.log`、空文件 | 400 |
| 上传超过 `MAX_UPLOAD_BYTES`（默认 1MB） | 413 |
| JSON 缺少 `sample_id` 或请求体非 JSON/multipart | 400 |
| `run_id` 不存在 | 404 |
| `run_id` 已完成审批 | 409（不重复建单） |
| Pydantic 请求体校验失败（如缺 `approved`） | 422 |
| 真实模型调用失败 | 重试 1 次 → 兜底报告返回 200，不走到 500 |
| 阻塞的图调用 / 审批恢复 | `await asyncio.to_thread(...)` 放入线程池，避免阻塞事件循环；SQLite 连接 `check_same_thread=False` |
| Demo 模式等待 | `await asyncio.sleep(...)`，不阻塞其它请求 |

**6）批量并行与多入口复用**

- `app/batch_graph.py` 用 LangGraph `Send` API 把多份日志分发到并行 `triage_one` 节点，`results` 用 `operator.add` 聚合，最后 `summarize` 汇总——展示同一套 service 能力如何被图编排复用；
- MCP Server（`FastMCP`）直接调用 `service.triage_log_file` / `search_history`，不重复业务逻辑；`create_ticket` 为独立 mock 工具，Skill 规定必须用户明确同意才能调用；
- CLI / 评测脚本通过 `scripts/triage.py`、`scripts/evaluate.py`、`scripts/evaluate_retrieval.py` 复用同一套 `triage_log_file`。

### API 一览

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/health` | 健康检查：`status` / `demo_mode` / `model` |
| `GET` | `/api/config` | 前端配置：`demo_mode` / `model` |
| `GET` | `/api/samples` | 样例日志列表（`id`、文件名、大小；不返回 ground truth） |
| `GET` | `/api/samples/{id}` | 样例日志原文（供「查看日志」抽屉） |
| `POST` | `/api/triage` | 开始分析：JSON `{"sample_id": "..."}` 或 multipart 上传 `.log`；返回报告并停在 `awaiting_review` |
| `POST` | `/api/triage/{run_id}/decision` | 人工决策：`{"approved": true/false, "comment": ""}`；批准才返回 `ticket_id` |
| `GET` | `/api/triage/{run_id}` | 读取当前状态 / 报告（刷新恢复） |
| `GET` | `/api/history?query=&k=3` | 检索相似历史案例（TF-IDF 分数） |

完整请求/响应示例与错误码见 [docs/api.md](docs/api.md)，更多设计说明见 [docs/architecture.md](docs/architecture.md)。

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

## 界面截图与演示视频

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
│   ├── main.py              # FastAPI 入口：REST API + web/ 静态托管 + 上传校验
│   ├── api_models.py        # 请求模型（DecisionRequest 等）
│   ├── config.py            # 环境变量与路径配置
│   ├── service.py           # start_triage / resume_triage / get_triage / history
│   ├── run_store.py         # run_id → 报告/状态/工单 的 JSON 持久化（锁 + 原子写）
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
