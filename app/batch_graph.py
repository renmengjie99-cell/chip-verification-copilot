import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from .service import triage_log_file


class BatchState(TypedDict):
    log_paths: list[str]
    reports: Annotated[list[dict], operator.add]
    summary: str


def build_batch_graph():
    def dispatch(state: BatchState):
        return [Send("triage_one", {"log_path": p}) for p in state["log_paths"]]

    def triage_one(state: dict):
        result = triage_log_file(state["log_path"], approve_ticket=False)
        return {"reports": [result["report"]]}

    def summarize(state: BatchState):
        return {"summary": f"共分析 {len(state['reports'])} 个日志"}

    def prepare(state: BatchState):
        return {}

    builder = StateGraph(BatchState)
    builder.add_node("prepare", prepare)
    builder.add_node("triage_one", triage_one)
    builder.add_node("summarize", summarize)
    builder.add_edge(START, "prepare")
    # dispatch 是条件边函数：返回 N 个 Send，就创建 N 个 triage_one 任务
    builder.add_conditional_edges("prepare", dispatch, ["triage_one"])
    builder.add_edge("triage_one", "summarize")
    builder.add_edge("summarize", END)
    return builder.compile()


if __name__ == "__main__":
    from .config import DATA_DIR

    graph = build_batch_graph()
    result = graph.invoke(
        {
            "log_paths": [
                str(DATA_DIR / "logs" / "burst_mismatch_00.log"),
                str(DATA_DIR / "logs" / "timeout_02.log"),
            ],
            "reports": [],
            "summary": "",
        }
    )
    print(result["summary"])
    for report in result["reports"]:
        print("-", report["test_name"], report["failure_type"])
