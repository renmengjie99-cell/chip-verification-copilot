from mcp.server.fastmcp import FastMCP

from app.service import search_history, triage_log_file

mcp = FastMCP("chip-verification-copilot")


@mcp.tool()
def triage_log(path: str) -> dict:
    """分析一份 UVM 仿真日志，返回结构化 triage 报告。path 是服务器上的日志路径。"""
    result = triage_log_file(path, approve_ticket=False)
    return result["report"]


@mcp.tool()
def search_similar_cases(query: str, k: int = 3) -> list[dict]:
    """检索相似的历史失败案例。query 可以是错误码、组件名或日志片段。"""
    return search_history(query, k)


@mcp.tool()
def create_ticket(summary: str) -> str:
    """创建工单（MVP 为 mock）。只有在用户明确确认后才能调用。"""
    return f"TCK-{abs(hash(summary)) % 10000:04d}"


if __name__ == "__main__":
    mcp.run()
