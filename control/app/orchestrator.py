"""7-step detonation state machine with single-flight lock and guaranteed rewind."""

from __future__ import annotations

import asyncio
import hashlib
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from .box_client import BoxClient
from .config import Settings, settings
from .db import Database
from .models import (
    EgressAuditEntry,
    FilesystemDiff,
    Phase,
    RunSource,
    RunSummary,
    Severity,
    TelemetryEvent,
    Layer,
)
from .scoring import score_report
from .sprites_client import ChamberClient
from .triage_agent import TriageAgent


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue]] = {}

    def subscribe(self, run_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._subs.setdefault(run_id, set()).add(q)
        return q

    def unsubscribe(self, run_id: str, q: asyncio.Queue) -> None:
        subs = self._subs.get(run_id)
        if subs:
            subs.discard(q)
            if not subs:
                self._subs.pop(run_id, None)

    async def publish(self, run_id: str, item: dict[str, Any]) -> None:
        for q in list(self._subs.get(run_id, set())):
            try:
                q.put_nowait(item)
            except asyncio.QueueFull:
                pass


class Orchestrator:
    def __init__(
        self,
        db: Database,
        chamber: ChamberClient,
        box: BoxClient,
        triage: TriageAgent,
        bus: EventBus,
        cfg: Settings = settings,
    ) -> None:
        self.db = db
        self.chamber = chamber
        self.box = box
        self.triage = triage
        self.bus = bus
        self.cfg = cfg
        self.lock = asyncio.Lock()
        self._last_trigger: dict[str, float] = {}
        self._tasks: set[asyncio.Task] = set()

    def check_cooldown(self, ip: str) -> bool:
        now = time.monotonic()
        last = self._last_trigger.get(ip, 0.0)
        if now - last < 5.0:
            return False
        self._last_trigger[ip] = now
        return True

    async def emit(
        self,
        run_id: str,
        phase: Phase,
        layer: Layer,
        severity: Severity,
        message: str,
        raw: dict | None = None,
    ) -> TelemetryEvent:
        ev = await self.db.add_event(TelemetryEvent(
            run_id=run_id,
            ts_ms=int(time.time() * 1000),
            phase=phase,
            layer=layer,
            severity=severity,
            message=message,
            raw_json=raw,
        ))
        await self.bus.publish(run_id, {"type": "event", "data": ev.model_dump()})
        return ev

    async def create_run(
        self,
        filename: str,
        data: bytes,
        source: RunSource,
        box_file_id: str | None = None,
    ) -> RunSummary:
        run_id = uuid.uuid4().hex[:12]
        run = RunSummary(
            id=run_id,
            filename=filename,
            sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data),
            source=source,
            box_file_id=box_file_id,
            status="QUEUED",
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        await self.db.insert_run(run)
        task = asyncio.create_task(self.execute(run, data))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return run

    async def execute(self, run: RunSummary, data: bytes) -> RunSummary | None:
        run_id = run.id
        baseline_hash = ""
        report: Any = None
        egress: list[EgressAuditEntry] = []
        started_ms = int(time.time() * 1000)
        verdict: str | None = None
        risk_score = 0
        post_hash = ""
        rollback_ms = 0

        await self.chamber.acquire_keep_awake()
        try:
            async with self.lock:
                await self.emit(run_id, "INTAKE", "CONTROL", "INFO",
                                f"admitted {run.filename} ({run.size_bytes} bytes) sha256={run.sha256[:16]}...")
                await self.db.update_run(run_id, status="SNAPSHOT", checkpoint_id=self.cfg.golden_checkpoint_id)

                # Step 1: T-0 baseline on pristine chamber
                baseline_hash = await self.chamber.snapshot()
                await self.emit(run_id, "SNAPSHOT", "SNAP", "OK",
                                f"T-0 baseline hash {baseline_hash[:16]}... | checkpoint {self.cfg.golden_checkpoint_id}",
                                {"hash": baseline_hash, "checkpoint_id": self.cfg.golden_checkpoint_id})

                # Step 2: transfer artifact via native binary write (octet-stream)
                await self.db.update_run(run_id, status="DETONATING")
                await self.emit(run_id, "DETONATE", "PULL", "INFO",
                                f"transferring {run.filename} to /tmp/quarantine")
                remote_path = await self.chamber.write_artifact(run.filename, data)

                # Step 3: 3-layer chamber detonation (streamed telemetry)
                report = await self.chamber.detonate(remote_path, run_id, self._forward_chamber_event)

                # Step 4: Egress Audit + deterministic scoring
                # Fly stores egress records with up to ~1 minute of lag; poll briefly
                # so blocked domains appear in the run's proof when available.
                await self.db.update_run(run_id, status="AUDITING")
                until_ms = int(time.time() * 1000) + 1000
                egress: list[EgressAuditEntry] = []
                for attempt in range(3):
                    egress = await self.chamber.egress_audit(started_ms - 2000, until_ms)
                    if egress or not report.signals.egress_attempts or attempt == 2:
                        break
                    await asyncio.sleep(0.5)
                for entry in egress:
                    await self.emit(run_id, "AUDIT", "EGRESS", "HOSTILE",
                                    f"egress audit: {entry.action.upper()} {entry.domain} ({entry.reason})",
                                    entry.model_dump())
                verdict, risk_score, breakdown = score_report(report, egress)
                await self.emit(run_id, "AUDIT", "CONTROL", "INFO",
                                f"deterministic verdict {verdict} · risk {risk_score}/100 · "
                                f"{len(breakdown)} signals · env secrets exposed={report.env_secrets_exposed}",
                                {"breakdown": breakdown})
        except Exception as exc:
            await self.emit(run_id, "AUDIT", "CONTROL", "HOSTILE", f"detonation error: {exc}")
            await self.db.update_run(run_id, status="ERROR")
            await self.bus.publish(run_id, {"type": "done", "data": None})
            return await self.db.get_run(run_id)
        finally:
            # Step 5: guaranteed rollback to golden checkpoint v1
            try:
                await self.db.update_run(run_id, status="ROLLING_BACK")
                await self.emit(run_id, "REWIND", "REWIND", "INFO",
                                f"POST /restore {self.cfg.golden_checkpoint_id} in progress")
                rollback_ms = await self.chamber.restore(self.cfg.golden_checkpoint_id)
                post_hash = await self.chamber.snapshot()
                verified = bool(baseline_hash) and baseline_hash == post_hash
                await self.emit(run_id, "REWIND", "VERIFY", "OK" if verified else "HOSTILE",
                                f"rollback {rollback_ms}ms · T-0 {baseline_hash[:12]} == T+2 {post_hash[:12]} → {verified}",
                                {"baseline_hash": baseline_hash, "post_rollback_hash": post_hash,
                                 "rollback_ms": rollback_ms, "verified_clean": verified})
            except Exception as exc:
                await self.emit(run_id, "REWIND", "REWIND", "HOSTILE", f"rollback failed: {exc}")
            finally:
                await self.chamber.release_keep_awake()

        try:
            # Fly stores egress audit records with up to ~1 minute of lag. After
            # the rewind has already completed, wait briefly for real audit proof.
            if not egress and report.signals.egress_attempts:
                for _ in range(25):
                    await asyncio.sleep(1.0)
                    egress = await self.chamber.egress_audit(
                        started_ms - 2000, int(time.time() * 1000) + 1000
                    )
                    if egress:
                        for entry in egress:
                            await self.emit(run_id, "AUDIT", "EGRESS", "HOSTILE",
                                            f"egress audit: {entry.action.upper()} {entry.domain} ({entry.reason})",
                                            entry.model_dump())
                        break

            added = [p for p in report.added_files if "/tmp/quarantine/" not in p]
            modified = [p for p in report.modified_files if "/tmp/quarantine/" not in p]
            diff = FilesystemDiff(
                run_id=run_id,
                baseline_hash=baseline_hash,
                dirty_hash=report.dirty_hash,
                post_rollback_hash=post_hash,
                added_files=added,
                modified_files=modified,
                egress_blocked=egress + [
                    EgressAuditEntry(
                        domain=d, action="denied",
                        reason="denied by egress policy (chamber observed)",
                        timestamp=datetime.now(timezone.utc).isoformat(),
                    )
                    for d in report.signals.egress_attempts
                    if d not in {e.domain for e in egress}
                ],
                env_secrets_exposed=report.env_secrets_exposed,
            )
            breakdown = score_report(report, egress)[2]
            diff.dossier_markdown = await self.triage.write_dossier(
                run.filename, run.sha256, verdict or "CLEAN", risk_score, breakdown, diff
            )
            await self.db.save_diff(diff)

            box_url: str | None = None
            if self.cfg.is_sprites:
                try:
                    box_url = await self.box.upload_dossier(run.filename, diff.dossier_markdown)
                    if box_url:
                        await self.emit(run_id, "REWIND", "CONTROL", "OK",
                                        "Forensic Dossier exported to /Bulkhead-Verified",
                                        {"box_dossier_url": box_url})
                except Exception as exc:
                    await self.emit(run_id, "REWIND", "CONTROL", "WARN",
                                    f"Box dossier upload failed: {exc}")

            updated = await self.db.update_run(
                run_id,
                status="COMPLETE",
                verdict=verdict,
                risk_score=risk_score,
                rollback_ms=rollback_ms,
                verified_clean=baseline_hash == post_hash,
                box_dossier_url=box_url,
            )
            _ = updated
            final_run = await self.db.get_run(run_id)
            await self.bus.publish(run_id, {"type": "done", "data": final_run.model_dump() if final_run else None})
            return final_run
        except Exception as exc:
            await self.emit(run_id, "REWIND", "CONTROL", "HOSTILE", f"finalization error: {exc}")
            await self.db.update_run(run_id, status="ERROR")
            await self.bus.publish(run_id, {"type": "done", "data": None})
            return await self.db.get_run(run_id)

    async def _forward_chamber_event(self, ev: TelemetryEvent) -> None:
        await self.emit(ev.run_id, ev.phase, ev.layer, ev.severity, ev.message, ev.raw_json)
