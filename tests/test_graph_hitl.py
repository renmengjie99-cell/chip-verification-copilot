from langgraph.types import Command

from app import analyzer, run_store, service
from app.graph import build_graph
from app.models import RootCause, TriageReport


def fake_analyze(events, similar_cases):
    return TriageReport(
        test_name="axi_burst_test",
        failure_type="burst_mismatch",
        root_causes=[
            RootCause(
                cause="driver 侧 burst length 配置错误",
                evidence="Unexpected burst length: exp=16 got=4",
                confidence=0.6,
            )
        ],
        suggested_fix="检查 driver 的 burst_len 计算",
        missing_tests=["宽传输 burst_len 定向用例"],
        needs_human_review=True,
    )


def test_graph_interrupts_before_ticket(monkeypatch):
    monkeypatch.setattr(analyzer, "analyze", fake_analyze)
    graph = build_graph("data/history.jsonl")
    cfg = {"configurable": {"thread_id": "hitl-approve"}}

    paused = graph.invoke({"log_path": "data/logs/burst_mismatch_00.log"}, cfg)
    assert paused.get("__interrupt__")
    assert paused["report"]["failure_type"] == "burst_mismatch"
    assert paused.get("ticket_id") is None
    assert paused.get("approved") is None

    final = graph.invoke(Command(resume={"approved": True, "comment": "确认建单"}), cfg)
    assert final["approved"] is True
    assert final["comment"] == "确认建单"
    assert final["ticket_id"] == "TCK-1001"


def test_graph_reject_creates_no_ticket(monkeypatch):
    monkeypatch.setattr(analyzer, "analyze", fake_analyze)
    graph = build_graph("data/history.jsonl")
    cfg = {"configurable": {"thread_id": "hitl-reject"}}

    paused = graph.invoke({"log_path": "data/logs/burst_mismatch_00.log"}, cfg)
    assert paused.get("__interrupt__")

    final = graph.invoke(Command(resume={"approved": False, "comment": "证据不足"}), cfg)
    assert final["approved"] is False
    assert final["ticket_id"] is None


def test_real_service_sqlite_resume_after_restart(isolated_config, monkeypatch):
    from app import config

    monkeypatch.setattr(config, "DEMO_MODE", False)
    monkeypatch.setattr(analyzer, "analyze", fake_analyze)
    service.reset_runtime()

    started = service.start_triage(str(config.LOGS_DIR / "burst_mismatch_00.log"))
    assert started["status"] == "awaiting_review"
    assert started["ticket_id"] is None
    assert started["approval_prompt"]
    run_id = started["run_id"]

    # 模拟进程重启：丢掉内存里的 graph / checkpointer，重新从 SQLite 加载
    service.reset_runtime()

    resumed = service.resume_triage(run_id, True, "同意建单")
    assert resumed["status"] == "approved"
    assert resumed["ticket_id"] == "TCK-1001"

    view = service.get_triage(run_id)
    assert view["status"] == "approved"
    assert view["ticket_id"] == "TCK-1001"
    assert view["comment"] == "同意建单"


def test_real_service_reject_and_duplicate_decision(isolated_config, monkeypatch):
    from app import config

    monkeypatch.setattr(config, "DEMO_MODE", False)
    monkeypatch.setattr(analyzer, "analyze", fake_analyze)
    service.reset_runtime()

    started = service.start_triage(str(config.LOGS_DIR / "burst_mismatch_05.log"))
    run_id = started["run_id"]
    rejected = service.resume_triage(run_id, False, "不建单")
    assert rejected["status"] == "rejected"
    assert rejected["ticket_id"] is None

    import pytest

    with pytest.raises(service.AlreadyDecidedError):
        service.resume_triage(run_id, True)

    record = run_store.get_run(run_id)
    assert record["ticket_id"] is None
