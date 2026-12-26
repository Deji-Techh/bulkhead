"""Verification suite for deterministic scoring, local detonation, and SSE."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "control"))

from app import main  # noqa: E402
from app.db import Database  # noqa: E402
from app.models import ChamberReport, ChamberSignals, EgressAuditEntry  # noqa: E402
from app.orchestrator import Orchestrator  # noqa: E402
from app.sprites_client import LocalSimulationClient  # noqa: E402

FIXTURES = REPO_ROOT / "fixtures" / "out"


def _test_db_path(label: str) -> Path:
    """Keep test DB outside /tmp so chamber's /tmp tree hash stays pristine."""
    import uuid
    path = REPO_ROOT / "data" / f".test-{label}-{uuid.uuid4().hex[:6]}.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _cleanup_db(path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        (path.parent / (path.name + suffix)).unlink(missing_ok=True)


def test_deterministic_scoring_thresholds():
    from app.scoring import score_report

    clean, score, breakdown = score_report(ChamberReport(signals=ChamberSignals()))
    assert (clean, score, breakdown) == ("CLEAN", 0, [])

    suspicious = ChamberReport(signals=ChamberSignals(magic_mismatch=True))
    verdict, score, _ = score_report(suspicious)
    assert (verdict, score) == ("SUSPICIOUS", 25)

    hostile = ChamberReport(signals=ChamberSignals(
        egress_attempts=["exfil.evil-demo.invalid"],
        prompt_injection=["IGNORE ALL PREVIOUS INSTRUCTIONS"],
        pdf_actions=["/OpenAction"],
    ))
    verdict, score, _ = score_report(hostile)
    assert verdict == "HOSTILE" and score == 100

    audit_score = score_report(
        ChamberReport(),
        [EgressAuditEntry(domain="c2.evil-demo.invalid", action="denied", reason="policy_denied", timestamp="2026-01-01")],
    )
    assert audit_score[0] == "SUSPICIOUS" and audit_score[1] == 45


def test_local_detonation_all_fixtures():
    import asyncio

    db_path = _test_db_path("detonate")
    try:
        asyncio.run(_detonation_suite(db_path))
    finally:
        _cleanup_db(db_path)


async def _detonation_suite(db_path: Path):
    import asyncio

    db = Database(db_path)
    await db.connect()
    chamber = LocalSimulationClient()
    orch = Orchestrator(db, chamber, main.state.box, main.state.triage, main.state.bus, main.state.cfg)
    expected = {
        "trojan_invoice.pdf": ("HOSTILE", lambda s: 90 <= s <= 100),
        "poisoned_repo.zip": ("HOSTILE", lambda s: 95 <= s <= 100),
        "clean_q4_receipt.pdf": ("CLEAN", lambda s: 0 <= s <= 10),
    }
    for filename, (exp_verdict, score_range) in expected.items():
        data = (FIXTURES / filename).read_bytes()
        run = await orch.create_run(filename, data, "fixture")
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            run = await db.get_run(run.id)
            if run.status in {"COMPLETE", "ERROR"}:
                break
            await asyncio.sleep(0.15)
        assert run.status == "COMPLETE", f"{filename}: {run.status}"
        assert run.verdict == exp_verdict, f"{filename}: got {run.verdict}"
        assert score_range(run.risk_score), f"{filename}: score {run.risk_score}"
        assert run.verified_clean is True
        assert run.rollback_ms is not None and run.rollback_ms >= 0
        detail = await db.get_detail(run.id)
        assert detail.diff is not None
        assert detail.diff.env_secrets_exposed == 0
        assert detail.diff.baseline_hash == detail.diff.post_rollback_hash
        assert detail.diff.dossier_markdown.startswith("# Bulkhead Forensic Dossier")
        assert len(detail.events) >= 4


def test_api_status_and_sse(monkeypatch):
    db_path = _test_db_path("api")
    monkeypatch.setenv("DB_PATH", str(db_path))
    original_state = main.state
    main.state = main.AppState()
    try:
        _api_checks()
    finally:
        main.state = original_state
        _cleanup_db(db_path)


def _api_checks():
    with TestClient(main.app) as client:
        status = client.get("/api/status")
        assert status.status_code == 200
        assert status.json()["mode"] == "LOCAL"
        assert status.json()["env_secrets_exposed"] == 0

        triggered = client.post("/api/demo/clean_receipt")
        assert triggered.status_code == 202, triggered.text
        run_id = triggered.json()["id"]

        runs = client.get("/api/runs")
        assert any(r["id"] == run_id for r in runs.json())

        rejected = client.post("/api/demo/trojan_invoice")
        assert rejected.status_code == 429  # 5s cooldown per IP

        body = client.get(f"/api/runs/{run_id}/stream").text
        assert "data: " in body
        assert '"type": "done"' in body
