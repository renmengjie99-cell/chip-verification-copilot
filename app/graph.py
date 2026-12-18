from __future__ import annotations

from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from . import analyzer
from .log_parser import error_events, parse_log_file
from .retrieval import HistoryRetriever, load_history


class TriageState(TypedDict, total=False):
    log_path: str
    events: list
    query: str
    similar_cases: list
    report: dict | None
    approved: bool
    comment: str
    ticket_id: str | None


def build_graph(history_path: str, checkpointer=None):
    """构建 triage 图。checkpointer 为空时默认使用 InMemorySaver。"""
    retriever = HistoryRetriever(load_history(history_path))

    def parse_node(state: TriageState):
        events = parse_log_file(state["log_path"])
        errors = error_events(events)
        query = "\n".join(e.raw for e in errors)
        return {"events": [e.model_dump() for e in events], "query": query}

    def retrieve_node(state: TriageState):
        return {"similar_cases": retriever.search(state["query"], k=3)}

    def analyze_node(state: TriageState):
        from .models import LogEvent

        events = [LogEvent(**e) for e in state["events"]]
        report = analyzer.analyze(events, state["similar_cases"])
        if hasattr(report, "model_dump"):
            report = report.model_dump()
        return {"report": report}

    def review_node(state: TriageState):
        decision = interrupt(
            {
                "question": "是否根据这份报告创建工单？",
                "report": state["report"],
                "summary": {
                    "test_name": (state.get("report") or {}).get("test_name"),
                    "failure_type": (state.get("report") or {}).get("failure_type"),
                    "needs_human_review": (state.get("report") or {}).get("needs_human_review"),
                },
            }
        )
        if isinstance(decision, dict):
            approved = bool(decision.get("approved", False))
            comment = str(decision.get("comment", "") or "")
        else:
            approved = bool(decision)
            comment = ""
        return {"approved": approved, "comment": comment}

    def ticket_node(state: TriageState):
        if not state.get("approved"):
            return {"ticket_id": None}
        # MVP 演示用 mock 工单号；接入真实工单系统时替换这里
        return {"ticket_id": "TCK-1001"}

    builder = StateGraph(TriageState)
    builder.add_node("parse", parse_node)
    builder.add_node("retrieve", retrieve_node)
    builder.add_node("analyze", analyze_node)
    builder.add_node("review", review_node)
    builder.add_node("ticket", ticket_node)
    builder.add_edge(START, "parse")
    builder.add_edge("parse", "retrieve")
    builder.add_edge("retrieve", "analyze")
    builder.add_edge("analyze", "review")
    builder.add_edge("review", "ticket")
    builder.add_edge("ticket", END)
    return builder.compile(checkpointer=checkpointer or InMemorySaver())
