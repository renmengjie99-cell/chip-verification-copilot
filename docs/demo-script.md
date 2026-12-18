# 3 分钟演示脚本

## 演示前准备

**零 Key 演示（推荐默认）**

```bash
# 方式 A：Docker
docker compose up --build
# 方式 B：本地
pip install -r requirements.txt
# .env 不填 DEEPSEEK_API_KEY，或直接设置 DEMO_MODE=1
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

浏览器打开 `http://localhost:8000`，右上角应显示「演示模式」。

**真实模式演示（可选）**

在 `.env` 中配置 `DEEPSEEK_API_KEY=sk-xxxx`、`DEMO_MODE=0` 后启动，右上角徽标变为「真实模式」；单条分析约 2–7 秒。

---

## 演示步骤（约 3 分钟）

### 1. 开场与页面（约 20 秒）

- 标题：**Chip Verification Copilot —— UVM 仿真日志根因分析 + 人工审批**。
- 指一下顶栏：演示/真实模式徽标、API 文档、GitHub。
- 左侧是 10 条样例日志与上传入口；右侧五个步骤：解析日志 → 检索案例 → 根因分析 → 人工确认 → 创建工单。
- 强调一句话定位：**"分析完会停在人工确认，批准前绝不建单。"**

### 2. 选择样例并开始分析（约 45 秒）

- 默认已选中 `burst_mismatch_00.log`，点击「开始分析」。
- 讲解步骤条：解析错误事件 → TF-IDF 检索相似历史案例 → DeepSeek 生成结构化根因报告。
- 报告出现后依次介绍：
  - 标题 `axi_burst_test`、失败类型 `burst_mismatch`、需人工复核徽标；
  - 根因候选：按置信度排序，每条有进度条、数值与日志证据代码块；
  - 建议修复 + 建议补充测试；
  - 左侧「相似历史案例 Top 3」：H006/H001（AXI_BURST_LEN）等及相似度分数。
- 补充架构：LangGraph 节点 + `interrupt` 停在 `review` 节点，所以此时 `ticket_id` 还是空的。

### 3. 日志原文抽屉（约 15 秒）

- 点击左上「查看日志」，右侧滑出日志原文，`UVM_ERROR` 行高亮。
- 说明：证据来自原始日志；前端渲染前做了 HTML 转义。

### 4. 批准并创建工单（约 35 秒）

- 点击绿色「批准并创建工单」→ 弹出确认框（日志、测试名、失败类型、根因数、需人工复核）→ 先点「取消」展示不会建单；
- 再点一次 → 「确认创建」→ 页面出现绿色横幅「已批准并创建工单 TCK-1001」，步骤条第 5 步变绿，「批准/拒绝」按钮消失。
- 说明：`POST /api/triage/{run_id}/decision` 用 `Command(resume=...)` 恢复图，`ticket` 节点才返回工单号（MVP 为 mock）。

### 5. 拒绝路径：仅返回报告（约 30 秒）

- 在左侧选择 `timeout_02.log` → 点击「开始分析」→ 等待报告；
- 点击「仅返回报告（不建单）」→ 琥珀色横幅「已拒绝，未创建工单」，步骤 4 标为拒绝、步骤 5 划线跳过，工单号不存在；
- 说明：拒绝同样会落库为 `rejected`，再提交决策返回 409（防重复建单）。

### 6. 收尾：功能与评测（约 35 秒）

- 刷新页面：报告与状态自动恢复（`localStorage` 的 `run_id` + `GET /api/triage/{run_id}` + SQLite Checkpointer）。
- 可选：上传一个自己的 `.log`（≤1MB），展示上传校验与关键词匹配的 Demo 兜底。
- 打开 README 的评测表：
  - 真实 `deepseek-chat` 全量 10 条：失败类型 10/10、根因关键词 10/10、Top-1 10/10、Schema 10/10，平均耗时 2.65s；
  - TF-IDF 检索 Recall@3 10/10；
  - 主动说明数据是 **10 条合成日志**，指标只证明链路有效，不代表真实芯片日志泛化。
- 点一下底部「API / MCP 用法」或 README 的 MCP 部分：Claude Code 可通过 `chip-copilot` MCP 工具调用 `triage_log` / `search_similar_cases`，`create_ticket` 必须用户明确同意。
- 结束语：**"让 AI 做解析和根因候选，把建单的决定权留给人。"**

---

## 常见问题兜底

| 现象 | 处理 |
| :--- | :--- |
| 页面徽标是演示模式 | 正常（未配置 Key）；如需真实模式在 `.env` 配 `DEEPSEEK_API_KEY` 并 `DEMO_MODE=0` 后重启 |
| 真实模式分析报错 | analyzer 会自动重试 1 次并返回兜底报告（`failure_type=unknown`、需人工复核），不会 500；检查 Key / 网络 |
| 刷新后报告消失 | 确认浏览器未禁用 `localStorage`；`data/runs.json`、`data/checkpoints.db` 是否被清理 |
| 上传被拒 | 只接受 `.log`、非空、≤1MB |
