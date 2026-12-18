"""FastAPI entry: triage API + optional static web console."""
from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, service
from .api_models import DecisionRequest

app = FastAPI(title="Chip Verification Copilot", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _list_samples() -> list[dict]:
    logs_dir = Path(config.LOGS_DIR)
    if not logs_dir.is_dir():
        return []
    return [
        {"id": p.name, "filename": p.name, "size": p.stat().st_size}
        for p in sorted(logs_dir.glob("*.log"))
        if p.is_file()
    ]


def _resolve_sample(sample_id: str) -> Path | None:
    if not sample_id or "/" in sample_id or "\\" in sample_id or ".." in sample_id:
        return None
    path = Path(config.LOGS_DIR) / sample_id
    if path.is_file() and path.suffix.lower() == ".log":
        return path
    return None


@app.get("/health")
def health():
    return {
        "status": "ok",
        "demo_mode": config.DEMO_MODE,
        "model": config.LLM_MODEL,
    }


@app.get("/api/config")
def get_config():
    return {
        "demo_mode": config.DEMO_MODE,
        "model": config.LLM_MODEL,
    }


@app.get("/api/samples")
def get_samples():
    return {"samples": _list_samples()}


@app.get("/api/samples/{sample_id}")
def get_sample(sample_id: str):
    path = _resolve_sample(sample_id)
    if path is None:
        raise HTTPException(status_code=404, detail="样例日志不存在")
    return {
        "id": sample_id,
        "filename": sample_id,
        "content": path.read_text(encoding="utf-8", errors="replace"),
    }


async def _read_upload_form(request: Request) -> tuple[str, bytes]:
    form = await request.form()
    upload = form.get("file")
    if upload is None or not hasattr(upload, "filename"):
        raise HTTPException(status_code=400, detail="缺少上传文件字段 file")
    filename = Path(upload.filename or "").name
    if not filename:
        raise HTTPException(status_code=400, detail="文件名为空")
    if not filename.lower().endswith(".log"):
        raise HTTPException(status_code=400, detail="只支持 .log 文件")
    data = await upload.read()
    if len(data) == 0:
        raise HTTPException(status_code=400, detail="文件为空")
    if len(data) > config.MAX_UPLOAD_BYTES:
        limit_kb = config.MAX_UPLOAD_BYTES // 1024
        raise HTTPException(status_code=413, detail=f"文件不能超过 {limit_kb}KB")
    return filename, data


@app.post("/api/triage")
async def create_triage(request: Request):
    """支持 multipart 上传 .log，或 JSON {"sample_id": "..."}。"""
    content_type = (request.headers.get("content-type") or "").lower()
    log_path: Path
    log_name: str

    if content_type.startswith("multipart/form-data"):
        filename, data = await _read_upload_form(request)
        upload_dir = Path(config.UPLOAD_DIR)
        upload_dir.mkdir(parents=True, exist_ok=True)
        target = upload_dir / f"{uuid4().hex}.log"
        target.write_bytes(data)
        log_path, log_name = target, filename
    else:
        try:
            payload = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="请求体必须是 JSON 或 multipart/form-data") from exc
        if not isinstance(payload, dict) or not payload.get("sample_id"):
            raise HTTPException(status_code=400, detail="缺少 sample_id")
        sample_id = str(payload["sample_id"])
        resolved = _resolve_sample(sample_id)
        if resolved is None:
            raise HTTPException(status_code=404, detail="样例日志不存在")
        log_path, log_name = resolved, sample_id

    if config.DEMO_MODE and config.DEMO_DELAY_SECONDS > 0:
        await asyncio.sleep(float(config.DEMO_DELAY_SECONDS))

    try:
        return await asyncio.to_thread(
            service.start_triage,
            str(log_path),
            log_name=log_name,
        )
    except service.LogNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"分析失败: {exc}") from exc


@app.post("/api/triage/{run_id}/decision")
async def decide_triage(run_id: str, body: DecisionRequest):
    try:
        return await asyncio.to_thread(
            service.resume_triage,
            run_id,
            body.approved,
            body.comment,
        )
    except service.RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail="run_id 不存在") from exc
    except service.AlreadyDecidedError as exc:
        raise HTTPException(status_code=409, detail=f"该任务已完成审批（{exc}）") from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"审批恢复失败: {exc}") from exc


@app.get("/api/triage/{run_id}")
def read_triage(run_id: str):
    try:
        return service.get_triage(run_id)
    except service.RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail="run_id 不存在") from exc


@app.get("/api/history")
def get_history(query: str = "", k: int = 3):
    cleaned = (query or "").strip()
    k = max(1, min(int(k), 10))
    if not cleaned:
        return {"query": "", "k": k, "results": []}
    return {"query": cleaned, "k": k, "results": service.search_history(cleaned, k)}


# 静态 Web 控制台（阶段 2 放入 web/index.html 后自动生效）
WEB_DIR = config.PROJECT_ROOT / "web"
if (WEB_DIR / "index.html").is_file():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
else:

    @app.get("/")
    def root():
        return JSONResponse(
            {
                "message": "Chip Verification Copilot API",
                "health": "/health",
                "docs": "/docs",
                "samples": "/api/samples",
            }
        )
