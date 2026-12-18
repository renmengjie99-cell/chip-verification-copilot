import re
from pathlib import Path

from .models import LogEvent

LINE_RE = re.compile(
    r"^\[(?P<timestamp>[^\]]+)\]\s+"
    r"(?P<severity>UVM_INFO|UVM_WARNING|UVM_ERROR|UVM_FATAL|INFO|WARNING|ERROR|FATAL)\s+"
    r"(?:@\s*(?P<sim_time>\d+):\s*)?"
    r"(?P<component>[^\s\[]+)?\s*"
    r"(?:\[(?P<tag>[^\]]+)\])?\s*"
    r"(?P<message>.*)$"
)


def parse_log_text(text: str) -> list[LogEvent]:
    events: list[LogEvent] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        m = LINE_RE.match(stripped)
        if not m:
            continue
        events.append(
            LogEvent(
                timestamp=m.group("timestamp"),
                severity=m.group("severity"),
                sim_time=int(m.group("sim_time")) if m.group("sim_time") else None,
                component=m.group("component"),
                tag=m.group("tag"),
                message=m.group("message").strip(),
                raw=stripped,
            )
        )
    return events


def parse_log_file(path: str | Path) -> list[LogEvent]:
    return parse_log_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def error_events(events: list[LogEvent]) -> list[LogEvent]:
    return [e for e in events if e.severity in {"UVM_ERROR", "UVM_FATAL", "ERROR", "FATAL"}]
