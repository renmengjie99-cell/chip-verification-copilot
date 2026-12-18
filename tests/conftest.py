import os
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# 测试默认走演示模式，且不等待模拟延迟
os.environ["DEMO_MODE"] = "1"
os.environ["DEMO_DELAY_SECONDS"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

from app import config, service  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def isolated_config(tmp_path, monkeypatch):
    """把运行时文件重定向到临时目录；保留真实合成数据与 demo fixture。"""
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setattr(config, "DEMO_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(config, "RUNS_PATH", tmp_path / "runs.json")
    monkeypatch.setattr(config, "CHECKPOINT_DB_PATH", tmp_path / "checkpoints.db")
    monkeypatch.setattr(config, "CHECKPOINTER", "sqlite")
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 1024 * 1024)
    service.reset_runtime()
    yield tmp_path
    service.reset_runtime()


@pytest.fixture
def client(isolated_config):
    return TestClient(app)
