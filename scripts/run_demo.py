from app.config import DATA_DIR
from app.report import format_report_markdown
from app.service import get_graph
from langgraph.types import Command

graph = get_graph()
config = {"configurable": {"thread_id": "demo-1"}}
log_path = DATA_DIR / "logs" / "burst_mismatch_00.log"

result = graph.invoke({"log_path": str(log_path)}, config)
print("是否触发人工审批:", bool(result.get("__interrupt__")))

if result.get("__interrupt__"):
    result = graph.invoke(Command(resume={"approved": True}), config)

print(format_report_markdown(result["report"]))
print("工单号:", result.get("ticket_id"))
