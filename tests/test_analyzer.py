from app import analyzer
from app.models import LogEvent, RootCause, TriageReport


def _events():
    return [
        LogEvent(
            timestamp="2026-11-19 10:00:01.000",
            severity="UVM_INFO",
            component="reporter",
            tag="RNTST",
            sim_time=0,
            message="Running test axi_burst_test...",
            raw="[2026-11-19 10:00:01.000] UVM_INFO @ 0: reporter [RNTST] Running test axi_burst_test...",
        ),
        LogEvent(
            timestamp="2026-11-19 10:00:02.000",
            severity="UVM_ERROR",
            component="uvm_test_top.env.axi_agent.monitor",
            tag="AXI_MON",
            sim_time=100,
            message="Unexpected burst length: exp=16 got=4",
            raw="[2026-11-19 10:00:02.000] UVM_ERROR @ 100: uvm_test_top.env.axi_agent.monitor [AXI_MON] Unexpected burst length: exp=16 got=4",
        ),
    ]


def test_analyzer_retries_once_then_falls_back(monkeypatch):
    calls = {"n": 0}

    class Boom:
        def invoke(self, messages):
            calls["n"] += 1
            raise ValueError("bad structured output")

    monkeypatch.setattr(analyzer, "get_structured_llm", lambda: Boom())
    report = analyzer.analyze(_events(), [])
    assert calls["n"] == 2
    assert report.needs_human_review is True
    assert report.failure_type == "unknown"
    assert report.test_name == "axi_burst_test"


def test_analyzer_success(monkeypatch):
    expected = TriageReport(
        test_name="axi_burst_test",
        failure_type="burst_mismatch",
        root_causes=[
            RootCause(cause="driver burst_len 错误", evidence="exp=16 got=4", confidence=0.5)
        ],
        suggested_fix="检查 driver",
        missing_tests=["宽传输用例"],
        needs_human_review=True,
    )

    class Fake:
        def invoke(self, messages):
            return expected

    monkeypatch.setattr(analyzer, "get_structured_llm", lambda: Fake())
    report = analyzer.analyze(_events(), [])
    assert report == expected
