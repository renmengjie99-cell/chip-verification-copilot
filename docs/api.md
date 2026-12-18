# API 说明

- 默认地址：`http://localhost:8000`
- 所有 JSON 响应使用 `application/json; charset=utf-8`
- 错误响应统一为 `{"detail": "错误说明"}`
- 交互式文档：启动后访问 `/docs`

## 状态与错误码

| 状态码 | 场景 |
| :---: | :--- |
| `200` | 成功 |
| `400` | 请求体格式错误、缺少字段、上传非 `.log`、文件为空 |
| `404` | 样例日志不存在、`run_id` 不存在 |
| `409` | 该 `run_id` 已完成审批，不能重复决策 |
| `413` | 上传文件超过 `MAX_UPLOAD_BYTES`（默认 1MB） |
| `500` | 服务内部异常（真实模型调用失败默认在 analyzer 内兜底，不走到这里） |
| `422` | Pydantic 请求体校验失败（如 `approved` 缺失） |

---

## GET /health

```json
{
  "status": "ok",
  "demo_mode": true,
  "model": "deepseek-chat"
}
```

## GET /api/config

```json
{
  "demo_mode": true,
  "model": "deepseek-chat"
}
```

`demo_mode=true`：未配置 Key 或 `DEMO_MODE=1`，`POST /api/triage` 回放 `data/demo_reports.json`。

## GET /api/samples

返回 `data/logs/*.log` 样例列表（不包含 ground truth 字段）：

```json
{
  "samples": [
    {"id": "burst_mismatch_00.log", "filename": "burst_mismatch_00.log", "size": 413},
    {"id": "burst_mismatch_05.log", "filename": "burst_mismatch_05.log", "size": 412}
  ]
}
```

## GET /api/samples/{id}

- `id` 必须是 `data/logs/` 下的 `.log` 文件名，不接受路径分隔符或 `..`
- 不存在返回 `404`

```json
{
  "id": "burst_mismatch_00.log",
  "filename": "burst_mismatch_00.log",
  "content": "[2026-11-19 10:00:01.000] UVM_INFO @ 0: reporter [RNTST] Running test axi_burst_test...\n..."
}
```

## POST /api/triage

开始分析，执行到人工审批点（`awaiting_review`）后返回；**不会创建工单**。

### 请求方式 A：JSON 选择样例

```bash
curl -X POST http://localhost:8000/api/triage \
  -H "Content-Type: application/json" \
  -d '{"sample_id":"burst_mismatch_00.log"}'
```

### 请求方式 B：multipart 上传 `.log`

```bash
curl -X POST http://localhost:8000/api/triage \
  -F "file=@data/logs/timeout_02.log"
```

- 字段名：`file`
- 只接受 `.log`，非空，大小 ≤ `MAX_UPLOAD_BYTES`（默认 1MB）
- 上传文件保存为 `data/uploads/<uuid>.log`；返回的 `log_name` 是原始文件名

### 响应示例

```json
{
  "run_id": "run_8a8eba5b5812",
  "status": "awaiting_review",
  "log_name": "burst_mismatch_00.log",
  "report": {
    "test_name": "axi_burst_test",
    "failure_type": "burst_mismatch",
    "root_causes": [
      {
        "cause": "AXI 驱动 burst_len 计算错误……",
        "evidence": "UVM_ERROR @ 100: ... Unexpected burst length: exp=16 got=4",
        "confidence": 0.55
      }
    ],
    "suggested_fix": "核查 axi_driver 中 burst_len 的计算逻辑……",
    "missing_tests": ["宽传输下 burst_len 计算用例"],
    "needs_human_review": true
  },
  "markdown": "# 验证失败分析：axi_burst_test\n\n**失败类型**：burst_mismatch\n...",
  "similar_cases": [
    {"case": {"id": "H006", "error_code": "AXI_BURST_LEN", "...": "..."}, "score": 0.60}
  ],
  "ticket_id": null,
  "approved": null,
  "comment": "",
  "demo_mode": true,
  "created_at": 1797582000.123,
  "decided_at": null,
  "approval_prompt": "是否根据这份报告创建工单？"
}
```

字段说明：

| 字段 | 说明 |
| :--- | :--- |
| `status` | `awaiting_review` / `approved` / `rejected` |
| `report` | `TriageReport` 结构化报告 |
| `markdown` | 与报告等价的 Markdown 文本（前端「复制报告」用） |
| `similar_cases` | TF-IDF Top-3，结构 `{"case": {...}, "score": 0.0~1.0}` |
| `ticket_id` | 待审批时为 `null`；批准后为工单号 |
| `approval_prompt` | 仅 `awaiting_review` 时返回 |

## POST /api/triage/{run_id}/decision

提交人工审批决定。

```bash
curl -X POST http://localhost:8000/api/triage/run_8a8eba5b5812/decision \
  -H "Content-Type: application/json" \
  -d '{"approved":true,"comment":"确认建单"}'
```

请求体：

```json
{"approved": true, "comment": "确认建单"}
```

- `approved: true` → 恢复图 → `ticket` 节点生成工单号（mock `TCK-1001`），状态变 `approved`
- `approved: false` → 不建单，`ticket_id` 为 `null`，状态变 `rejected`
- 已决策过的 `run_id` 再次提交 → `409`

响应示例（批准）：

```json
{
  "run_id": "run_8a8eba5b5812",
  "status": "approved",
  "approved": true,
  "ticket_id": "TCK-1001",
  "comment": "确认建单"
}
```

响应示例（拒绝）：

```json
{
  "run_id": "run_8a8eba5b5812",
  "status": "rejected",
  "approved": false,
  "ticket_id": null,
  "comment": "证据不足"
}
```

## GET /api/triage/{run_id}

读取当前状态与报告（刷新恢复用）；不存在返回 `404`。返回字段与 `POST /api/triage` 相同，`approval_prompt` 仅在待审批时非空。

## GET /api/history?query=...&k=3

TF-IDF 检索相似历史案例。

```bash
curl "http://localhost:8000/api/history?query=Unexpected%20burst%20length%3A%20exp%3D16%20got%3D4&k=3"
```

- `query` 为空时返回空列表
- `k` 会被限制在 `1..10`

```json
{
  "query": "Unexpected burst length: exp=16 got=4",
  "k": 3,
  "results": [
    {
      "case": {
        "id": "H006",
        "error_code": "AXI_BURST_LEN",
        "component": "uvm_test_top.env.axi_agent.driver",
        "message": "Unexpected burst length: exp=8 got=4",
        "root_cause": "驱动在宽传输场景下把 burst length 算小，未考虑数据位宽",
        "fix": "检查 axi_driver 的 burst_len 计算，宽传输时按 bytes_per_beat 换算",
        "tests": ["axi_wide_burst_test", "axi_burst_boundary_test"]
      },
      "score": 0.6002
    }
  ]
}
```
