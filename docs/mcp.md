# MCP 与 Claude Code Skill

项目提供两套面向 Agent 的接入方式：

1. **MCP Server**（`mcp_server/server.py`）：把 triage 能力暴露成标准 MCP 工具；
2. **Claude Code Skill**（`.claude/skills/chip-log-triage/SKILL.md`）：把"拿到一份日志后怎么问、怎么汇报、何时才能建单"固化成操作手册。

---

## MCP 工具

`FastMCP("chip-verification-copilot")` 提供三个工具：

| 工具 | 参数 | 返回 | 说明 |
| :--- | :--- | :--- | :--- |
| `triage_log` | `path: str` | `dict`（`TriageReport`） | 分析服务器上的日志并返回结构化报告；内部调用 `triage_log_file(path, approve_ticket=False)`，**自动拒绝建单** |
| `search_similar_cases` | `query: str, k: int = 3` | `list[dict]` | TF-IDF 检索相似历史案例（`[{"case": {...}, "score": 0.x}]`） |
| `create_ticket` | `summary: str` | `str` | 创建一个 mock 工单号（`TCK-xxxx`，基于摘要哈希）；**只有用户明确确认后才能调用** |

> `triage_log` 只读日志并产出报告，不会改动任何文件或工单；`create_ticket` 是唯一的"写"动作，且目前为 mock。

---

## 配置步骤

1. 在项目根目录准备好 Python 环境（`.venv` 或 conda 均可）并安装依赖：
   ```bash
   pip install -r requirements.txt
   ```
2. 复制示例配置：
   ```bash
   cp .mcp.json.example .mcp.json
   ```
3. 编辑 `.mcp.json`：
   - `command`：改成你本机环境的 Python 可执行文件绝对路径
   - `env.PYTHONPATH`：改成项目根目录绝对路径（保证 `python -m mcp_server.server` 能找到 `app` 和 `mcp_server` 包）

   Windows 示例：
   ```json
   {
     "mcpServers": {
       "chip-copilot": {
         "command": "D:\\work\\chip-verification-copilot\\.venv\\Scripts\\python.exe",
         "args": ["-m", "mcp_server.server"],
         "env": {
           "PYTHONPATH": "D:\\work\\chip-verification-copilot"
         }
       }
     }
   }
   ```
   Linux / macOS 示例：
   ```json
   {
     "mcpServers": {
       "chip-copilot": {
         "command": "/path/to/chip-verification-copilot/.venv/bin/python",
         "args": ["-m", "mcp_server.server"],
         "env": {
           "PYTHONPATH": "/path/to/chip-verification-copilot"
         }
       }
     }
   }
   ```
4. 重启 Claude Code（或重新加载 MCP）。在 Claude Code 中查看 MCP 工具，应能看到 `chip-copilot` 下的 `triage_log`、`search_similar_cases`、`create_ticket`。

> `.mcp.json` 已在 `.gitignore` 中，不会提交到仓库；仓库只保留 `.mcp.json.example` 占位配置。

---

## 在 Claude Code 中的典型流程

1. 用户：`帮我分析一下 data/logs/burst_mismatch_05.log`
2. Claude 调用 `triage_log("data/logs/burst_mismatch_05.log")`，得到结构化报告；
3. Claude 按 Skill 的输出模板整理成中文报告（失败类型、根因候选 + 证据、建议修复、建议补充测试、是否需要人工复核）；
4. Claude 询问："是否要创建工单？"
5. 只有用户明确回答"要 / 确认"后，Claude 才调用 `create_ticket(summary)`，返回 mock 工单号。

如果用户只想知道原因、并不需要工单，Claude 不得调用 `create_ticket`。

---

## Skill 说明

位置：`.claude/skills/chip-log-triage/SKILL.md`，frontmatter：

```yaml
name: chip-log-triage
description: 分析芯片验证/UVM 仿真日志，定位 UVM_ERROR、UVM_FATAL 的根因并生成中文报告。当用户给出 .log 文件、要求分析回归失败、总结仿真错误或创建验证工单时使用。
```

Skill 固化了：

- **何时使用**：用户给出 `.log`、回归出现 `UVM_ERROR` / `UVM_FATAL` / `TIMEOUT`、需要整理根因或补充测试；
- **工作流**：确认路径 → 优先调用 MCP `triage_log`（不可用时 `python -m scripts.triage <log>`）→ 整理固定模板报告 → `needs_human_review=true` 时提醒人工复核 → 询问是否建单 → **只有明确同意才调用 `create_ticket`**；
- **输出模板**：结论 / 根因候选（含置信度与证据）/ 建议修复 / 建议补充测试；
- **安全边界**：不修改 RTL、Testbench 或脚本；不编造日志中不存在的信号/地址/错误码；证据不足时降低置信度并标记人工复核；报告不写入 API Key、密码或内网地址。

---

## 安全与排查

- MCP Server 以当前用户权限在本机运行，可读取 `path` 指向的日志文件；只让它分析可信目录下的日志。
- 真实模式的 `DEEPSEEK_API_KEY` 来自项目根目录 `.env` 或系统环境变量；不要把 `.env` 提交到仓库。
- 若 Claude Code 看不到工具：
  1. 在项目根目录手动执行 `python -m mcp_server.server`，确认能正常启动不报 `ModuleNotFoundError`；
  2. 检查 `.mcp.json` 的 `command` 是否是已安装依赖的那个 Python，`PYTHONPATH` 是否指向项目根目录；
  3. 重启 Claude Code 后再次查看 MCP 工具列表。
