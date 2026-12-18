"""Triage service: start / resume / query with SQLite checkpointing and Demo fixtures."""
from __future__ import annotations

import copy
import json
import sqlite3
import time
from pathlib import Path
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from . import config, run_store
from .graph import build_graph
from .log_parser import error_events, parse_log_file
from .report import format_report_markdown
from .retrieval import HistoryRetriever, load_history

APPROVAL_PROMPT = "是否根据这份报告创建工单？"

_retriever: HistoryRetriever | None = None
_graph = None
_checkpointer = None
_conn: sqlite3.Connection | None = None


class RunNotFoundError(LookupError):
    """run_id 不存在。"""


class AlreadyDecidedError(RuntimeError):
    """该 run 已经完成审批，不能重复决策。"""


class LogNotFoundError(FileNotFoundError):
    """日志文件不存在。"""


def reset_runtime() -> None:
    """清除缓存的图 / 检索器 / SQLite 连接（测试和重启模拟用）。"""
    global _retriever, _graph, _checkpointer, _conn
    if _conn is not None:
        try:
            _conn.close()
        except Exception:
            pass
    _retriever = None
    _graph = None
    _checkpointer = None
    _conn = None


def get_retriever() -> HistoryRetriever:
    global _retriever
    if _retriever is None:
        _retriever = HistoryRetriever(load_history(config.HISTORY_PATH))
    return _retriever


def search_history(query: str, k: int = 3) -> list[dict]:
    k = max(1, min(int(k), 10))
    return get_retriever().search(query, k)


def _get_checkpointer():
    global _checkpointer, _conn
    if _checkpointer is None:
        if config.CHECKPOINTER == "sqlite":
            db_path = Path(config.CHECKPOINT_DB_PATH)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(str(db_path), check_same_thread=False)
            saver = SqliteSaver(_conn)
            saver.setup()
            _checkpointer = saver
        else:
            _checkpointer = InMemorySaver()
    return _checkpointer


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph(str(config.HISTORY_PATH), checkpointer=_get_checkpointer())
    return _graph


# ---------------------------------------------------------------- Demo fixtures
_KEYWORD_TO_SAMPLE = (
    ("burst", "burst_mismatch_00.log"),
    ("timeout", "timeout_02.log"),
    ("reset", "reset_race_03.log"),
    ("mismatch", "data_mismatch_01.log"),
    ("syntax", "compile_error_04.log"),
    ("compile", "compile_error_04.log"),
)


def _builtin_fallback_report() -> dict:
    return {
        "test_name": "unknown_test",
        "failure_type": "unknown",
        "root_causes": [
            {
                "cause": "演示 fixture 缺失，返回占位报告",
                "evidence": "data/demo_reports.json 不存在或无法解析",
                "confidence": 0.0,
            }
        ],
        "suggested_fix": "运行 scripts/make_demo_reports.py 生成演示报告，或配置 DEEPSEEK_API_KEY 使用真实模式。",
        "missing_tests": ["人工复核日志并补充定向用例"],
        "needs_human_review": True,
    }


def load_demo_reports() -> dict:
    path = Path(config.DEMO_REPORTS_PATH)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if isinstance(data, dict) and isinstance(data.get("reports"), dict):
        return data["reports"]
    return data if isinstance(data, dict) else {}


def _pick_demo_report(log_name: str, log_text: str) -> dict:
    reports = load_demo_reports()
    if log_name in reports:
        return copy.deepcopy(reports[log_name])
    haystack = f"{log_name}\n{log_text}".lower()
    for keyword, sample_name in _KEYWORD_TO_SAMPLE:
        if keyword in haystack and sample_name in reports:
            return copy.deepcopy(reports[sample_name])
    if reports:
        return copy.deepcopy(next(iter(reports.values())))
    return _builtin_fallback_report()


def _similar_cases_for(path: Path) -> list[dict]:
    try:
        events = parse_log_file(path)
        errors = error_events(events)
        query = "\n".join(e.raw for e in errors) or "\n".join(e.raw for e in events)
        if not query.strip():
            return []
        return get_retriever().search(query, k=3)
    except Exception:
        return []


# ---------------------------------------------------------------- public views
def _view(record: dict) -> dict:
    status = record.get("status")
    return {
        "run_id": record.get("run_id"),
        "status": status,
        "log_name": record.get("log_name", ""),
        "report": record.get("report"),
        "markdown": record.get("markdown", ""),
        "similar_cases": record.get("similar_cases", []),
        "ticket_id": record.get("ticket_id"),
        "approved": record.get("approved"),
        "comment": record.get("comment", ""),
        "demo_mode": bool(record.get("demo_mode", False)),
        "created_at": record.get("created_at"),
        "decided_at": record.get("decided_at"),
        "approval_prompt": APPROVAL_PROMPT if status == "awaiting_review" else None,
    }


def get_triage(run_id: str) -> dict:
    record = run_store.get_run(run_id)
    if record is None:
        raise RunNotFoundError(run_id)
    return _view(record)


# ---------------------------------------------------------------- start / resume
def start_triage(
    log_path: str,
    *,
    log_name: str | None = None,
    demo_mode: bool | None = None,
) -> dict:
    """第一阶段：解析 → 检索 → 分析，停在人工审批点（不建单）。"""
    path = Path(log_path)
    name = log_name or path.name
    if not path.is_file():
        raise LogNotFoundError(f"日志文件不存在: {name}")

    demo = config.DEMO_MODE if demo_mode is None else bool(demo_mode)
    run_id = f"run_{uuid4().hex[:12]}"
    thread_id = str(uuid4())
    now = time.time()

    if demo:
        log_text = path.read_text(encoding="utf-8", errors="replace")
        report = _pick_demo_report(name, log_text)
        record = {
            "run_id": run_id,
            "thread_id": thread_id,
            "log_name": name,
            "log_path": str(path),
            "status": "awaiting_review",
            "report": report,
            "markdown": format_report_markdown(report),
            "similar_cases": _similar_cases_for(path),
            "ticket_id": None,
            "approved": None,
            "comment": "",
            "demo_mode": True,
            "created_at": now,
            "decided_at": None,
        }
        run_store.create_run(record)
        return _view(record)

    graph = get_graph()
    thread_config = {"configurable": {"thread_id": thread_id}}
    result = graph.invoke({"log_path": str(path)}, thread_config)
    report = result.get("report")
    if not isinstance(report, dict):
        raise RuntimeError("模型未返回有效报告")
    record = {
        "run_id": run_id,
        "thread_id": thread_id,
        "log_name": name,
        "log_path": str(path),
        "status": "awaiting_review",
        "report": report,
        "markdown": format_report_markdown(report),
        "similar_cases": result.get("similar_cases", []),
        "ticket_id": None,
        "approved": None,
        "comment": "",
        "demo_mode": False,
        "created_at": now,
        "decided_at": None,
    }
    run_store.create_run(record)
    return _view(record)


def resume_triage(run_id: str, approved: bool, comment: str = "") -> dict:
    """第二阶段：按人工决策恢复流程；只有 approved=True 才生成工单号。"""
    record = run_store.get_run(run_id)
    if record is None:
        raise RunNotFoundError(run_id)
    if record.get("status") != "awaiting_review":
        raise AlreadyDecidedError(str(record.get("status")))

    approved = bool(approved)
    comment = str(comment or "")
    next_status = "approved" if approved else "rejected"
    ticket_id = None

    if not record.get("demo_mode", False):
        graph = get_graph()
        thread_config = {"configurable": {"thread_id": record["thread_id"]}}
        result = graph.invoke(
            Command(resume={"approved": approved, "comment": comment}),
            thread_config,
        )
        if approved:
            ticket_id = result.get("ticket_id")
    elif approved:
        # Demo 模式的 mock 工单号，与真实图路径保持一致
        ticket_id = "TCK-1001"

    updated = run_store.update_run(
        run_id,
        status=next_status,
        approved=approved,
        ticket_id=ticket_id if approved else None,
        comment=comment,
        decided_at=time.time(),
    )
    return {
        "run_id": run_id,
        "status": next_status,
        "approved": approved,
        "ticket_id": updated.get("ticket_id") if updated else None,
        "comment": comment,
    }


def triage_log_file(path: str, approve_ticket: bool = False) -> dict:
    """CLI / 评测脚本兼容薄封装：start + resume（默认拒绝建单）。"""
    started = start_triage(str(path))
    decided = resume_triage(started["run_id"], approved=bool(approve_ticket))
    return {
        "report": started["report"],
        "ticket_id": decided["ticket_id"],
        "approved": decided["approved"],
    }
