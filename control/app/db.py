"""Async SQLite persistence for runs, telemetry, and filesystem diffs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import aiosqlite

from .models import (
    EgressAuditEntry,
    FilesystemDiff,
    RunDetail,
    RunSummary,
    TelemetryEvent,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    source TEXT NOT NULL CHECK(source IN ('box', 'fixture', 'upload')),
    box_file_id TEXT,
    status TEXT NOT NULL CHECK(status IN (
        'QUEUED', 'SNAPSHOT', 'DETONATING', 'AUDITING', 'ROLLING_BACK', 'COMPLETE', 'ERROR'
    )),
    verdict TEXT CHECK(verdict IN ('CLEAN', 'SUSPICIOUS', 'HOSTILE')),
    risk_score INTEGER DEFAULT 0,
    checkpoint_id TEXT,
    rollback_ms INTEGER,
    verified_clean INTEGER DEFAULT 0,
    box_dossier_url TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS telemetry_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    ts_ms INTEGER NOT NULL,
    phase TEXT NOT NULL,
    layer TEXT NOT NULL,
    severity TEXT NOT NULL CHECK(severity IN ('INFO', 'WARN', 'HOSTILE', 'OK')),
    message TEXT NOT NULL,
    raw_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_run_id ON telemetry_events(run_id, id);

CREATE TABLE IF NOT EXISTS artifacts_diff (
    run_id TEXT PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,
    baseline_hash TEXT NOT NULL,
    dirty_hash TEXT NOT NULL,
    post_rollback_hash TEXT NOT NULL,
    added_files_json TEXT NOT NULL,
    modified_files_json TEXT NOT NULL,
    egress_blocked_json TEXT NOT NULL,
    env_secrets_exposed INTEGER NOT NULL DEFAULT 0,
    dossier_markdown TEXT NOT NULL
);
"""


def _run_from_row(row: aiosqlite.Row) -> RunSummary:
    return RunSummary(
        id=row["id"],
        filename=row["filename"],
        sha256=row["sha256"],
        size_bytes=row["size_bytes"],
        source=row["source"],
        box_file_id=row["box_file_id"],
        status=row["status"],
        verdict=row["verdict"],
        risk_score=row["risk_score"],
        checkpoint_id=row["checkpoint_id"],
        rollback_ms=row["rollback_ms"],
        verified_clean=bool(row["verified_clean"]),
        box_dossier_url=row["box_dossier_url"],
        created_at=row["created_at"],
    )


def _event_from_row(row: aiosqlite.Row) -> TelemetryEvent:
    raw = row["raw_json"]
    return TelemetryEvent(
        id=row["id"],
        run_id=row["run_id"],
        ts_ms=row["ts_ms"],
        phase=row["phase"],
        layer=row["layer"],
        severity=row["severity"],
        message=row["message"],
        raw_json=json.loads(raw) if raw else None,
    )


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    async def connect(self) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("PRAGMA journal_mode=WAL")
            await db.executescript(SCHEMA)
            await db.commit()

    async def insert_run(self, run: RunSummary) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """INSERT OR REPLACE INTO runs (
                    id, filename, sha256, size_bytes, source, box_file_id, status,
                    verdict, risk_score, checkpoint_id, rollback_ms, verified_clean,
                    box_dossier_url, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run.id, run.filename, run.sha256, run.size_bytes, run.source,
                    run.box_file_id, run.status, run.verdict, run.risk_score,
                    run.checkpoint_id, run.rollback_ms, int(run.verified_clean),
                    run.box_dossier_url, run.created_at,
                ),
            )
            await db.commit()

    async def update_run(self, run_id: str, **fields: Any) -> None:
        if not fields:
            return
        if "verified_clean" in fields:
            fields["verified_clean"] = int(bool(fields["verified_clean"]))
        cols = ", ".join(f"{k} = ?" for k in fields)
        async with aiosqlite.connect(self.path) as db:
            await db.execute(f"UPDATE runs SET {cols} WHERE id = ?", (*fields.values(), run_id))
            await db.commit()

    async def get_run(self, run_id: str) -> RunSummary | None:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM runs WHERE id = ?", (run_id,)) as cur:
                row = await cur.fetchone()
                return _run_from_row(row) if row else None

    async def list_runs(self, limit: int = 100) -> list[RunSummary]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
            ) as cur:
                return [_run_from_row(r) for r in await cur.fetchall()]

    async def count_neutralized(self) -> int:
        async with aiosqlite.connect(self.path) as db:
            async with db.execute(
                "SELECT COUNT(*) FROM runs WHERE status = 'COMPLETE'"
            ) as cur:
                row = await cur.fetchone()
                return int(row[0]) if row else 0

    async def add_event(self, event: TelemetryEvent) -> TelemetryEvent:
        raw = json.dumps(event.raw_json, default=str) if event.raw_json else None
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute(
                """INSERT INTO telemetry_events
                   (run_id, ts_ms, phase, layer, severity, message, raw_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (event.run_id, event.ts_ms, event.phase, event.layer,
                 event.severity, event.message, raw),
            )
            await db.commit()
            event.id = int(cur.lastrowid)
            return event

    async def get_events(self, run_id: str) -> list[TelemetryEvent]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM telemetry_events WHERE run_id = ? ORDER BY id", (run_id,)
            ) as cur:
                return [_event_from_row(r) for r in await cur.fetchall()]

    async def save_diff(self, diff: FilesystemDiff) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """INSERT OR REPLACE INTO artifacts_diff (
                    run_id, baseline_hash, dirty_hash, post_rollback_hash,
                    added_files_json, modified_files_json, egress_blocked_json,
                    env_secrets_exposed, dossier_markdown
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    diff.run_id, diff.baseline_hash, diff.dirty_hash,
                    diff.post_rollback_hash, json.dumps(diff.added_files),
                    json.dumps(diff.modified_files),
                    json.dumps([e.model_dump() for e in diff.egress_blocked]),
                    diff.env_secrets_exposed, diff.dossier_markdown,
                ),
            )
            await db.commit()

    async def get_diff(self, run_id: str) -> FilesystemDiff | None:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM artifacts_diff WHERE run_id = ?", (run_id,)
            ) as cur:
                row = await cur.fetchone()
                if not row:
                    return None
                return FilesystemDiff(
                    run_id=row["run_id"],
                    baseline_hash=row["baseline_hash"],
                    dirty_hash=row["dirty_hash"],
                    post_rollback_hash=row["post_rollback_hash"],
                    added_files=json.loads(row["added_files_json"]),
                    modified_files=json.loads(row["modified_files_json"]),
                    egress_blocked=[EgressAuditEntry(**e) for e in json.loads(row["egress_blocked_json"])],
                    env_secrets_exposed=row["env_secrets_exposed"],
                    dossier_markdown=row["dossier_markdown"],
                )

    async def get_detail(self, run_id: str) -> RunDetail | None:
        run = await self.get_run(run_id)
        if not run:
            return None
        return RunDetail(
            run=run,
            events=await self.get_events(run_id),
            diff=await self.get_diff(run_id),
        )
