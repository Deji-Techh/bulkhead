"""Sprites 2 NDJSON client + full local simulation client.

All Sprites 2 paths and schemas are verified against docs/sprites-2-openapi.json
(version 2026-12-01).
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable

import httpx

from .config import Settings, settings
from .models import ChamberReport, EgressAuditEntry, TelemetryEvent

REPO_ROOT = Path(__file__).resolve().parents[2]
QUARANTINE_DIR = Path("/tmp/quarantine")
MAX_NATIVE_WRITE = 16 * 1024 * 1024  # fs/write hard cap per OpenAPI spec
EventCB = Callable[[TelemetryEvent], Awaitable[None] | None]


def safe_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", Path(name).name)[:120] or "artifact.bin"


async def _ndjson_objects(lines: AsyncIterator[str]) -> AsyncIterator[dict[str, Any]]:
    async for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            yield obj


def _raise_for_error_event(obj: dict[str, Any]) -> None:
    if obj.get("type") != "error":
        return
    err = obj.get("error")
    if isinstance(err, dict):
        raise RuntimeError(f"sprite_error: {err.get('code', 'unknown')}: {err.get('message', err)}")
    raise RuntimeError(f"sprite_error: {err}")


def _event_from_chamber(obj: dict[str, Any], run_id: str) -> TelemetryEvent | None:
    if obj.get("type") != "event":
        return None
    return TelemetryEvent(
        run_id=run_id,
        ts_ms=int(time.time() * 1000),
        phase=str(obj.get("phase", "DETONATE")),
        layer=str(obj.get("layer", "EXEC")),
        severity=str(obj.get("severity", "INFO")),
        message=str(obj.get("message", "")),
        raw_json=obj.get("raw"),
    )


def _parse_egress_event(obj: dict[str, Any]) -> EgressAuditEntry | None:
    if obj.get("type") != "egress":
        return None
    data = obj.get("data")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            data = {"raw": data}
    if not isinstance(data, dict):
        data = {}
    # Verify Live Sprites 2 emits top-level `authority`/`decision`/`reason`;
    # older nested `data` records are supported too.
    merged = {**obj, **data}
    blob = json.dumps(merged, default=str)
    domain = (
        merged.get("domain") or merged.get("authority") or merged.get("host")
        or merged.get("hostname") or merged.get("dst") or merged.get("destination")
        or merged.get("url") or ""
    )
    if not domain:
        match = re.search(r"https?://([^/\s\"'<>]+)", blob)
        domain = match.group(1) if match else "unknown"
    domain = re.sub(r"^https?://", "", str(domain)).split("/")[0].split(":")[0]
    action_val = str(merged.get("decision") or merged.get("action") or merged.get("result") or "denied").lower()
    reason = str(
        merged.get("reason") or merged.get("error") or merged.get("policy")
        or ("policy_denied" if action_val in {"deny", "denied", "blocked", "refused"} else action_val)
    )
    action = "denied" if "deny" in action_val or "block" in action_val or "refus" in action_val else "allowed"
    ts = datetime.fromtimestamp(merged.get("at_ms", int(time.time() * 1000)) / 1000, tz=timezone.utc).isoformat()
    return EgressAuditEntry(domain=domain, action=action, reason=reason, timestamp=ts)


class ChamberClient:
    mode: str = "base"

    async def snapshot(self) -> str: ...
    async def write_artifact(self, filename: str, data: bytes) -> str: ...
    async def detonate(self, remote_path: str, run_id: str, on_event: EventCB) -> ChamberReport: ...
    async def egress_audit(self, since_ms: int, until_ms: int) -> list[EgressAuditEntry]: ...
    async def restore(self, checkpoint_id: str) -> int: ...
    async def acquire_keep_awake(self) -> None: ...
    async def release_keep_awake(self) -> None: ...


class SpritesAPIClient(ChamberClient):
    """Scoped-child-token Sprites 2 client targeting bulkhead-chamber only."""

    mode = "sprites"

    def __init__(self, cfg: Settings = settings) -> None:
        self.cfg = cfg
        self.base = cfg.sprites_api_base.rstrip("/")
        self.sprite = cfg.chamber_sprite_name
        self.headers = {
            "Authorization": f"Bearer {cfg.sprites_chamber_token}",
            "Sprites-Api-Version": cfg.sprites_api_version,
        }
        self._client = httpx.AsyncClient(base_url=self.base, headers=self.headers, timeout=120.0)

    async def close(self) -> None:
        await self._client.aclose()

    def _url(self, suffix: str) -> str:
        return f"/sprites/{self.sprite}{suffix}"

    async def _stream(self, method: str, url: str, **kwargs: Any) -> AsyncIterator[dict[str, Any]]:
        async with self._client.stream(method, url, **kwargs) as resp:
            if resp.status_code >= 400:
                body = (await resp.aread()).decode("utf-8", "replace")
                raise RuntimeError(f"sprites_http_{resp.status_code}: {body[:500]}")
            async for obj in _ndjson_objects(resp.aiter_lines()):
                _raise_for_error_event(obj)
                yield obj

    async def _exec_events(self, argv: list[str], timeout_ms: int) -> AsyncIterator[dict[str, Any]]:
        payload = {"argv": argv, "timeout_ms": timeout_ms}
        async for obj in self._stream("POST", self._url("/exec"), json=payload):
            yield obj

    async def _exec_text(self, argv: list[str], timeout_ms: int = 30000) -> str:
        chunks: list[str] = []
        async for obj in self._exec_events(argv, timeout_ms):
            if obj.get("type") in {"stdout", "stderr"}:
                chunks.append(str(obj.get("data", "")))
            elif obj.get("type") == "exec":
                chunks.append(str(obj.get("stdout", "")))
        return "".join(chunks)

    async def snapshot(self) -> str:
        raw = await self._exec_text(["python3", "/opt/bulkhead/fs_snapshot.py", "--compact"])
        for line in reversed(raw.splitlines()):
            try:
                obj = json.loads(line.strip())
                if "hash" in obj:
                    return str(obj["hash"])
            except json.JSONDecodeError:
                continue
        raise RuntimeError(f"snapshot_parse_failed: {raw[:300]}")

    async def write_artifact(self, filename: str, data: bytes) -> str:
        remote = f"/tmp/quarantine/{uuid.uuid4().hex[:8]}_{safe_filename(filename)}"
        if len(data) <= MAX_NATIVE_WRITE:
            resp = await self._client.put(
                self._url("/fs/write"),
                params={"path": remote, "mkdirParents": "true"},
                content=data,
                headers={"Content-Type": "application/octet-stream"},
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"fs_write_http_{resp.status_code}: {resp.text[:400]}")
            return remote

        # Files above the 16 MiB fs/write cap: stream base64 chunks over exec argv.
        await self._exec_text(["mkdir", "-p", "/tmp/quarantine"], timeout_ms=10000)
        for offset in range(0, len(data), 512 * 1024):
            chunk = base64.b64encode(data[offset:offset + 512 * 1024]).decode("ascii")
            await self._exec_text(
                ["python3", "-c", "import sys,base64;open(sys.argv[1],'ab').write(base64.b64decode(sys.argv[2]))", remote, chunk],
                timeout_ms=20000,
            )
        return remote

    async def detonate(self, remote_path: str, run_id: str, on_event: EventCB) -> ChamberReport:
        argv = [
            "python3", "/opt/bulkhead/detonate.py", remote_path,
            "--run-id", run_id,
            "--timeout-ms", str(max(1000, self.cfg.detonation_timeout_ms - 2000)),
        ]
        report: ChamberReport | None = None
        seen: set[str] = set()

        async def consume(text: str) -> None:
            nonlocal report
            for line in text.splitlines():
                line = line.strip()
                if not line.startswith("{") or line in seen:
                    continue
                seen.add(line)
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                ev = _event_from_chamber(obj, run_id)
                if ev:
                    await on_event(ev)
                elif obj.get("type") == "report":
                    report = ChamberReport(**obj)

        # Sprites /exec streams stdout as text `data` events (NDJSON of our
        # chamber's own JSONL), plus a final `exec` event with collected stdout.
        async for obj in self._exec_events(argv, self.cfg.detonation_timeout_ms):
            if obj.get("type") in {"stdout", "stderr"}:
                await consume(str(obj.get("data", "")))
            elif obj.get("type") == "exec":
                await consume(str(obj.get("stdout", "")))
                if obj.get("exit_status") not in (0, None):
                    raise RuntimeError(
                        f"chamber_exit_{obj.get('exit_status')}: {str(obj.get('stderr', ''))[:400]}"
                    )
        if report is None:
            raise RuntimeError("detonation_missing_report")
        return report

    async def egress_audit(self, since_ms: int, until_ms: int) -> list[EgressAuditEntry]:
        entries: list[EgressAuditEntry] = []
        params = {"since_ms": since_ms, "until_ms": until_ms}
        async for obj in self._stream("GET", self._url("/policy/network/audit"), params=params):
            parsed = _parse_egress_event(obj)
            if parsed:
                entries.append(parsed)
        return entries

    async def restore(self, checkpoint_id: str) -> int:
        started = time.monotonic()
        async for _ in self._stream("POST", self._url("/restore"), json={"id": checkpoint_id}):
            pass
        return int((time.monotonic() - started) * 1000)

    async def acquire_keep_awake(self) -> None:
        # Needs a full-access token; safe to skip when scoped child token declines.
        try:
            resp = await self._client.post(
                self._url("/keep-awake"), json={"duration_ms": 300000}
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"keep_awake_{resp.status_code}: {resp.text[:200]}")
        except Exception as exc:
            print(f"[bulkhead] keep-awake best-effort skipped: {exc}", file=sys.stderr)

    async def release_keep_awake(self) -> None:
        try:
            await self._client.delete(self._url("/keep-awake"))
        except Exception:
            pass


class LocalSimulationClient(ChamberClient):
    """Runs the real chamber code locally with simulated deny-all + instant rewind."""

    mode = "local"

    def __init__(self) -> None:
        self._python = sys.executable
        self._baseline: dict[str, bytes] | None = None
        self._last_egress: list[str] = []
        self._env = {
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "BULKHEAD_LOCAL_MODE": "1",
            "BULKHEAD_LOCAL_EXCLUDES": "/tmp/t3code-review-index-,/tmp/pytest-of-,/tmp/opencode",
        }

    async def _run_json(self, script: str, *args: str) -> dict[str, Any]:
        proc = await asyncio.create_subprocess_exec(
            self._python, str(REPO_ROOT / "chamber" / script), *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=self._env,
            cwd=str(REPO_ROOT),
        )
        out, err = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(f"local_{script}_failed: {err.decode('utf-8', 'replace')[:400]}")
        return json.loads(out.decode("utf-8", "replace").strip().splitlines()[-1])

    async def snapshot(self) -> str:
        result = await self._run_json("fs_snapshot.py", "--compact")
        return str(result["hash"])

    async def write_artifact(self, filename: str, data: bytes) -> str:
        path = QUARANTINE_DIR / f"{uuid.uuid4().hex[:8]}_{safe_filename(filename)}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        if self._baseline is None:
            sys.path.insert(0, str(REPO_ROOT / "chamber"))
            import fs_snapshot
            self._baseline = await asyncio.to_thread(fs_snapshot.read_tree)
        return str(path)

    async def detonate(self, remote_path: str, run_id: str, on_event: EventCB) -> ChamberReport:
        proc = await asyncio.create_subprocess_exec(
            self._python, str(REPO_ROOT / "chamber" / "detonate.py"), remote_path,
            "--run-id", run_id,
            "--timeout-ms", "12000",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=self._env,
            cwd=str(REPO_ROOT),
        )
        assert proc.stdout is not None
        report: ChamberReport | None = None
        async for raw in proc.stdout:
            try:
                obj = json.loads(raw.decode("utf-8", "replace").strip())
            except json.JSONDecodeError:
                continue
            ev = _event_from_chamber(obj, run_id)
            if ev:
                await on_event(ev)
            elif obj.get("type") == "report":
                report = ChamberReport(**obj)
        err = await proc.stderr.read()
        await proc.wait()
        if proc.returncode != 0:
            raise RuntimeError(f"local_detonate_failed: {err.decode('utf-8', 'replace')[:400]}")
        if report is None:
            raise RuntimeError("local_detonate_missing_report")
        self._last_egress = list(report.signals.egress_attempts)
        return report

    async def egress_audit(self, since_ms: int, until_ms: int) -> list[EgressAuditEntry]:
        ts = datetime.fromtimestamp(until_ms / 1000, tz=timezone.utc).isoformat()
        return [
            EgressAuditEntry(
                domain=domain,
                action="denied",
                reason="policy_denied (deny-all local simulation)",
                timestamp=ts,
            )
            for domain in self._last_egress
        ]

    async def restore(self, checkpoint_id: str) -> int:
        started = time.monotonic()
        if self._baseline is not None:
            sys.path.insert(0, str(REPO_ROOT / "chamber"))
            import fs_snapshot
            await asyncio.to_thread(fs_snapshot.rewind, self._baseline)
        return int((time.monotonic() - started) * 1000)

    async def acquire_keep_awake(self) -> None:
        return None

    async def release_keep_awake(self) -> None:
        return None


def build_chamber_client(cfg: Settings = settings) -> ChamberClient:
    return SpritesAPIClient(cfg) if cfg.is_sprites else LocalSimulationClient()
