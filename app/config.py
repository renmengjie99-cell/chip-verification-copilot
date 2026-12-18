"""Application configuration loaded from environment variables / .env."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


def _parse_bool(value: object, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


DATA_DIR = PROJECT_ROOT / "data"
HISTORY_PATH = DATA_DIR / "history.jsonl"
LOGS_DIR = DATA_DIR / "logs"
GROUND_TRUTH_PATH = DATA_DIR / "eval" / "ground_truth.jsonl"
DEMO_REPORTS_PATH = DATA_DIR / "demo_reports.json"
UPLOAD_DIR = DATA_DIR / "uploads"
RUNS_PATH = DATA_DIR / "runs.json"
CHECKPOINT_DB_PATH = DATA_DIR / "checkpoints.db"

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat").strip() or "deepseek-chat"

# 显式开启演示模式，或没有配置模型 Key 时自动进入演示模式
DEMO_MODE = _parse_bool(os.getenv("DEMO_MODE"), False) or not bool(DEEPSEEK_API_KEY)
DEMO_DELAY_SECONDS = float(os.getenv("DEMO_DELAY_SECONDS", "0.9") or 0)

# 存档后端：sqlite（默认，重启后可恢复）或 memory
CHECKPOINTER = os.getenv("CHECKPOINTER", "sqlite").strip().lower() or "sqlite"

# 上传日志大小上限（默认 1MB）
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(1024 * 1024)))

# CORS：仅允许本地来源（Web 页面同源部署时其实用不到）
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:8000,http://127.0.0.1:8000",
    ).split(",")
    if origin.strip()
]
