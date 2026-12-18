# 架构说明

> 配套架构图：[architecture-diagram.png](architecture-diagram.png) · [architecture-diagram.svg](architecture-diagram.svg)
> 项目闭环图：[project-loop.png](project-loop.png) · [project-loop.svg](project-loop.svg)

## 总览

```mermaid
flowchart LR
    subgraph Client["浏览器 / 外部调用方"]
        UI["Web 控制台<br/>web/index.html + app.js"]
        MCPC["MCP Client<br/>Claude Code + Skill"]
        CLI["CLI / 评测脚本"]
    end

    subgraph API["FastAPI（app/main.py）"]
        R1["/health · /api/config"]
        R2["/api/samples · /api/samples/{id}"]
        R3["POST /api/triage"]
        R4["POST /api/triage/{run_id}/decision"]
        R5["GET /api/triage/{run_id}"]
        R6["GET /api/history"]
        STATIC["StaticFiles<br/>web/"]
    end

    subgraph Core["业务核心"]
        SVC["service.py<br/>start_triage / resume_triage / get_triage"]
        STORE["run_store.py<br/>data/runs.json"]
        GRAPH["LangGraph<br/>TriageState"]
        CP[("SqliteSaver<br/>data/checkpoints.db")]
        PARSER["log_parser.py"]
        RET["retrieval.py<br/>TF-IDF Top-3"]
        AN["analyzer.py<br/>DeepSeek 结构化输出"]
        REPORT["report.py"]
        DEMO["data/demo_reports.json"]
        HIST["data/history.jsonl"]
    end

    UI --> R3 --> SVC
    UI --> R4 --> SVC
    UI --> R5 --> SVC
    UI --> R6 --> RET
    MCPC --> SVC
    CLI --> SVC
    SVC --> STORE
    SVC --> GRAPH
    GRAPH --> CP
    GRAPH --> PARSER
    GRAPH --> RET
    GRAPH --> AN
    RET --> HIST
    SVC --> REPORT
    SVC -.->|"DEMO_MODE=1 / 无 Key"| DEMO
```

## 目录与职责

| 模块 | 职责 |
| :--- | :--- |
| `app/main.py` | FastAPI 应用、CORS、REST API、`web/` 静态托管、上传校验（`.log`、≤1MB） |
| `app/config.py` | 加载 `.env` 与环境变量：`DEMO_MODE`、`CHECKPOINTER`、`MAX_UPLOAD_BYTES`、路径等 |
| `app/service.py` | 核心编排：`start_triage`（开始并停在审批点）、`resume_triage`（批准/拒绝）、`get_triage`、`search_history`、`triage_log_file`（CLI 兼容薄封装） |
| `app/run_store.py` | `run_id → 记录` 的 JSON 存储（线程锁 + 原子替换写），字段：`run_id / thread_id / log_name / log_path / status / report / markdown / similar_cases / ticket_id / approved / comment / demo_mode / created_at / decided_at` |
| `app/graph.py` | LangGraph 状态图：`parse → retrieve → analyze → review → ticket` |
| `app/analyzer.py` | DeepSeek 结构化输出：懒初始化模型、失败重试 1 次、兜底报告 |
| `app/log_parser.py` | 正则解析 UVM 日志行，抽取 `UVM_INFO/WARNING/ERROR/FATAL` 等事件 |
| `app/retrieval.py` | scikit-learn TF-IDF 余弦相似度，返回 Top-K 历史案例及分数 |
| `app/report.py` | 将结构化 `TriageReport` 渲染为 Markdown 报告 |
| `web/` | 原生 HTML + CSS + JS 控制台（无构建、无 CDN） |
| `mcp_server/server.py` | FastMCP Server：`triage_log`、`search_similar_cases`、`create_ticket` |
| `scripts/` | 合成数据生成、Demo fixture 生成、全量评测、检索评测、CLI triage |

## LangGraph 状态机

```mermaid
stateDiagram-v2
    [*] --> parse
    parse --> retrieve
    retrieve --> analyze
    analyze --> review
    review --> ticket: Command(resume={"approved", "comment"})
    ticket --> [*]
```

`TriageState` 字段（`TypedDict, total=False`）：

| 字段 | 说明 |
| :--- | :--- |
| `log_path` | 待分析日志的服务器路径 |
| `events` | 解析后的日志事件列表 |
| `query` | 由错误事件原文拼成的检索查询 |
| `similar_cases` | TF-IDF 检索出的 Top-3 历史案例（含 score） |
| `report` | 结构化 `TriageReport`（dict） |
| `approved` / `comment` | 人工审批决策与备注 |
| `ticket_id` | 批准后的工单号（mock：`TCK-1001`），拒绝为 `null` |

节点说明：

1. **parse**：`parse_log_file` 解析日志 → `error_events` 筛选 `UVM_ERROR / UVM_FATAL / ERROR / FATAL` → 拼查询；
2. **retrieve**：`HistoryRetriever.search(query, k=3)`；
3. **analyze**：`analyzer.analyze(events, similar_cases)`；
4. **review**：调用 `interrupt({...})` 暂停并返回当前状态；恢复时接收 `{"approved": bool, "comment": str}`；
5. **ticket**：`approved == true` 返回 `ticket_id = "TCK-1001"`，否则返回 `None`。

## HITL 时序（开始 / 审批分离）

```mermaid
sequenceDiagram
    participant U as 浏览器 / 调用方
    participant API as FastAPI
    participant S as service.py
    participant G as LangGraph
    participant DB as SqliteSaver
    U->>API: POST /api/triage {sample_id}
    API->>S: start_triage(log_path)
    S->>G: invoke({"log_path": ...}, thread_id)
    G->>G: parse → retrieve → analyze
    G->>G: review: interrupt()
    G-->>S: state + __interrupt__（含 report）
    S->>S: run_store.create_run(status=awaiting_review)
    S-->>U: {run_id, status, report, markdown, similar_cases, approval_prompt}
    U->>API: POST /api/triage/{run_id}/decision {approved: true}
    API->>S: resume_triage(run_id, true, comment)
    S->>G: invoke(Command(resume={"approved": true}), thread_id)
    G->>G: review → ticket
    G-->>S: {approved: true, ticket_id: "TCK-1001"}
    S->>S: run_store.update_run(status=approved, ticket_id)
    S-->>U: {run_id, status, approved, ticket_id}
```

关键约束：

- `POST /api/triage` **不会**自动恢复图，因此不会自动建单；
- `POST .../decision` 对不存在的 `run_id` 返回 404，对已决策的 `run_id` 返回 409（不重复建单）；
- `approved=false` 时 `ticket_id` 强制为 `null`。

## 持久化

- **图状态**：`CHECKPOINTER=sqlite`（默认）时使用 `SqliteSaver`，数据库 `data/checkpoints.db`；`thread_id` 存在 `run_store` 记录中。重启后 `resume_triage` 用相同 `thread_id` 可从 SQLite 恢复中断状态。
- **运行记录**：`data/runs.json` 保存报告、状态、工单、时间戳；刷新页面时前端用 `localStorage` 里的 `run_id` 调 `GET /api/triage/{run_id}` 恢复界面。
- **测试隔离**：测试用临时目录替换 `RUNS_PATH`、`CHECKPOINT_DB_PATH`、`UPLOAD_DIR`；`service.reset_runtime()` 用于模拟进程重启。

## Demo 模式

- 触发条件：`DEMO_MODE=1` 或未配置 `DEEPSEEK_API_KEY`；
- `start_triage` 不创建图、不调用模型：按文件名在 `data/demo_reports.json` 中精确匹配；上传文件若文件名不在其中，则按日志/文件名关键词映射（`burst` / `timeout` / `reset` / `mismatch` / `syntax` / `compile`）；否则回退到第一条 fixture；
- 相似案例用与真实模式相同的 TF-IDF 检索计算；
- `resume_triage` 仍走审批规则：批准返回 `TCK-1001`，拒绝返回 `null`；
- 接口层在 Demo 模式下额外 `await asyncio.sleep(DEMO_DELAY_SECONDS)` 模拟分析耗时（默认 0.9s，测试设为 0）。

`data/demo_reports.json` 来源：`scripts/make_demo_reports.py` 用真实 `deepseek-chat` 对 10 份合成日志各分析一次后固化，文件内含 `_meta` 说明，不含任何 Key。

## 模型调用与兜底

- 模型懒初始化：`analyzer.get_structured_llm()` 首次调用时才 `init_chat_model("deepseek-chat")` 并 `.with_structured_output(TriageReport)`；没有 Key 时导入模块不会报错（Demo 模式可用）。
- 重试：结构化输出调用失败（网络错误、JSON 不合法等）重试 1 次；
- 兜底：仍失败则返回 `failure_type="unknown"`、`needs_human_review=True`、说明解析失败的 `TriageReport`，流程继续走到人工审批，不会 500；
- 评测中的 `schema_valid()` 会识别该兜底报告，不计入 Schema 合法率。

## Web 控制台

- 单页三块：顶栏（模式徽标 / API 文档 / GitHub）、左侧栏（日志选择 + 上传 + 相似历史案例）、右侧主区（步骤条 + 空状态/加载/报告）。
- 交互：前端定时动画推进步骤 1→3（P0 无 SSE）；报告返回后步骤 1–3 完成、第 4 步 active；批准后第 5 步绿色成功；拒绝后第 4 步琥珀色、第 5 步划线跳过。
- 安全：所有模型输出与日志内容在写入 DOM 前经过 HTML 转义；上传日志前端校验 `.log` / 1MB，后端再次校验扩展名 / 空文件 / 大小。
- 日志抽屉：样例日志通过 `GET /api/samples/{id}` 获取并缓存；上传日志直接使用页面内存中的文本；`UVM_ERROR / UVM_FATAL` 行高亮。

## 设计取舍与扩展点

| 取舍 | 原因 | 扩展方向 |
| :--- | :--- | :--- |
| `run_store` 用 JSON 文件 | 单机演示零依赖 | 换 PostgreSQL / SQLite 表，支持多实例 |
| 工单号为 mock `TCK-1001` | 聚焦 HITL 与报告质量 | `ticket_node` 接入 Jira / 内部工单 webhook |
| TF-IDF 检索 | 10 条案例规模足够、可解释、无需向量库 | 案例增多后换 BM25 / embedding 混合检索 |
| 前端步骤动画 | P0 不引入 SSE 复杂度 | `service`/`graph` 增加事件回调，暴露 `/api/triage/{run_id}/events` |
| 文档上传限制 1MB | 防止超长日志拖慢/撑爆上下文 | 大日志先摘要/分段再分析 |
