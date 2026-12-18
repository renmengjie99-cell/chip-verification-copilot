import json
from pathlib import Path

from app import config
from app.models import TriageReport


def test_demo_reports_cover_all_logs_and_validate():
    data = json.loads(Path(config.DEMO_REPORTS_PATH).read_text(encoding="utf-8"))
    reports = data["reports"]
    logs = {p.name for p in Path(config.LOGS_DIR).glob("*.log")}
    assert set(reports) == logs
    assert len(reports) == 10
    for name, report in reports.items():
        parsed = TriageReport.model_validate(report)
        assert parsed.failure_type != "unknown", name
        assert parsed.root_causes, name
        assert parsed.missing_tests, name
