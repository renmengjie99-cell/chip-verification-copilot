from pathlib import Path

DATA_LOGS = Path(__file__).resolve().parents[1] / "data" / "logs"


def test_health_and_config(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["demo_mode"] is True

    cfg = client.get("/api/config")
    assert cfg.status_code == 200
    body = cfg.json()
    assert body["demo_mode"] is True
    assert body["model"]


def test_samples_list_and_content(client):
    resp = client.get("/api/samples")
    assert resp.status_code == 200
    samples = resp.json()["samples"]
    assert len(samples) == 10
    assert all(s["filename"].endswith(".log") for s in samples)
    assert all(set(s.keys()) == {"id", "filename", "size"} for s in samples)

    first = samples[0]
    content = client.get(f"/api/samples/{first['id']}")
    assert content.status_code == 200
    assert "UVM_ERROR" in content.json()["content"]

    assert client.get("/api/samples/nope.log").status_code == 404
    assert client.get("/api/samples/..%2Fhistory.jsonl").status_code == 404


def test_demo_triage_approve_flow(client):
    resp = client.post("/api/triage", json={"sample_id": "burst_mismatch_00.log"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "awaiting_review"
    assert body["report"]["failure_type"] == "burst_mismatch"
    assert "根因候选" in body["markdown"]
    assert body["ticket_id"] is None
    assert body["approval_prompt"]
    assert len(body["similar_cases"]) == 3
    run_id = body["run_id"]

    got = client.get(f"/api/triage/{run_id}")
    assert got.status_code == 200
    assert got.json()["status"] == "awaiting_review"

    decision = client.post(
        f"/api/triage/{run_id}/decision",
        json={"approved": True, "comment": "确认"},
    )
    assert decision.status_code == 200
    assert decision.json()["status"] == "approved"
    assert decision.json()["ticket_id"] == "TCK-1001"

    again = client.post(f"/api/triage/{run_id}/decision", json={"approved": True})
    assert again.status_code == 409

    final = client.get(f"/api/triage/{run_id}").json()
    assert final["status"] == "approved"
    assert final["ticket_id"] == "TCK-1001"


def test_demo_triage_reject_flow(client):
    resp = client.post("/api/triage", json={"sample_id": "timeout_02.log"})
    assert resp.status_code == 200
    run_id = resp.json()["run_id"]

    decision = client.post(
        f"/api/triage/{run_id}/decision",
        json={"approved": False, "comment": "先不建单"},
    )
    assert decision.status_code == 200
    assert decision.json()["status"] == "rejected"
    assert decision.json()["ticket_id"] is None

    final = client.get(f"/api/triage/{run_id}").json()
    assert final["status"] == "rejected"
    assert final["ticket_id"] is None
    assert final["approval_prompt"] is None


def test_upload_log_and_validation(client):
    log_bytes = (DATA_LOGS / "data_mismatch_01.log").read_bytes()
    ok = client.post(
        "/api/triage",
        files={"file": ("my_upload.log", log_bytes, "text/plain")},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "awaiting_review"
    assert body["report"]["failure_type"] == "data_mismatch"
    assert body["log_name"] == "my_upload.log"

    bad_ext = client.post(
        "/api/triage",
        files={"file": ("evil.exe", b"hello", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400

    empty = client.post(
        "/api/triage",
        files={"file": ("empty.log", b"", "text/plain")},
    )
    assert empty.status_code == 400

    too_big = client.post(
        "/api/triage",
        files={"file": ("big.log", b"a" * (1024 * 1024 + 1), "text/plain")},
    )
    assert too_big.status_code == 413

    missing = client.post("/api/triage", json={"sample_id": "nope.log"})
    assert missing.status_code == 404

    empty_body = client.post("/api/triage", json={})
    assert empty_body.status_code == 400


def test_unknown_run_returns_404(client):
    assert client.get("/api/triage/run_missing").status_code == 404
    assert (
        client.post("/api/triage/run_missing/decision", json={"approved": True}).status_code
        == 404
    )


def test_history_endpoint(client):
    resp = client.get(
        "/api/history",
        params={"query": "Unexpected burst length: exp=16 got=4", "k": 3},
    )
    assert resp.status_code == 200
    results = resp.json()["results"]
    assert len(results) == 3
    assert results[0]["case"]["error_code"] == "AXI_BURST_LEN"
    assert results[0]["score"] > 0

    blank = client.get("/api/history", params={"query": ""})
    assert blank.status_code == 200
    assert blank.json()["results"] == []
