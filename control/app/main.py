"""Bulkhead control plane — FastAPI REST + SSE + static Blast Chamber UI."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .box_client import BoxClient, build_box_client
from .config import Settings, settings
from .db import Database
from .models import RunDetail, RunSummary
from .orchestrator import EventBus, Orchestrator
from .sprites_client import ChamberClient, build_chamber_client
from .triage_agent import TriageAgent

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = REPO_ROOT / "fixtures" / "out"
UI_DIST = Path(__file__).resolve().parents[1] / "ui" / "dist"

FIXTURES = {
    "trojan_invoice": ("trojan_invoice.pdf", "Trojan Invoice PDF", "HOSTILE"),
    "poisoned_repo": ("poisoned_repo.zip", "Poisoned Repo ZIP", "HOSTILE"),
    "clean_receipt": ("clean_q4_receipt.pdf", "Clean Receipt PDF", "CLEAN"),
}


class AppState:
    def __init__(self, cfg: Settings = settings) -> None:
        self.cfg = cfg
        self.db = Database(cfg.local_db_path)
        self.chamber: ChamberClient = build_chamber_client(cfg)
        self.box: BoxClient = build_box_client(cfg)
        self.bus = EventBus()
        self.triage = TriageAgent(self.box, cfg)
        self.orchestrator = Orchestrator(self.db, self.chamber, self.box, self.triage, self.bus, cfg)

    async def startup(self) -> None:
        await self.db.connect()

    async def shutdown(self) -> None:
        await self.box.close()
        if hasattr(self.chamber, "close"):
            await self.chamber.close()


state = AppState()


@asynccontextmanager
async def lifespan(_: FastAPI):
    await state.startup()
    try:
        yield
    finally:
        await state.shutdown()


app = FastAPI(title="Bulkhead — Zero-Trust Detonation Airlock", lifespan=lifespan)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.get("/api/status")
async def get_status() -> dict[str, Any]:
    return {
        "mode": state.chamber.mode.upper(),
        "control_sprite": "bulkhead-control",
        "chamber_sprite": state.cfg.chamber_sprite_name,
        "checkpoint_id": state.cfg.golden_checkpoint_id,
        "egress_policy": "DENY-ALL" if state.cfg.is_sprites else "DENY-ALL (SIMULATED)",
        "env_secrets_exposed": 0,
        "neutralized": await state.db.count_neutralized(),
        "box_connection": bool(await state.box.connection_id("box")),
        "openrouter_connection": bool(await state.box.connection_id("openrouter")),
        "unit": "BH-01",
    }


@app.get("/api/fixtures")
async def list_fixtures() -> list[dict[str, str]]:
    return [
        {"key": key, "filename": filename, "label": label, "expected": expected}
        for key, (filename, label, expected) in FIXTURES.items()
        if (FIXTURE_DIR / filename).is_file()
    ]


@app.get("/api/runs", response_model=list[RunSummary])
async def list_runs() -> list[RunSummary]:
    return await state.db.list_runs()


@app.get("/api/runs/{run_id}", response_model=RunDetail)
async def get_run(run_id: str) -> RunDetail:
    detail = await state.db.get_detail(run_id)
    if not detail:
        raise HTTPException(status_code=404, detail="run not found")
    return detail


@app.get("/api/runs/{run_id}/stream")
async def stream_run(run_id: str, request: Request) -> StreamingResponse:
    detail = await state.db.get_detail(run_id)
    if not detail:
        raise HTTPException(status_code=404, detail="run not found")
    q = state.bus.subscribe(run_id)

    async def generator():
        seen: set[int] = set()
        try:
            for ev in detail.events:
                if ev.id is not None:
                    seen.add(ev.id)
                yield f"data: {json.dumps({'type': 'event', 'data': ev.model_dump()})}\n\n"
            if detail.run.status in {"COMPLETE", "ERROR"}:
                yield f"data: {json.dumps({'type': 'done', 'data': detail.run.model_dump()})}\n\n"
                return
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(q.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if item.get("type") == "event":
                    eid = (item.get("data") or {}).get("id")
                    if eid in seen:
                        continue
                    if eid is not None:
                        seen.add(eid)
                yield f"data: {json.dumps(item)}\n\n"
                if item.get("type") == "done":
                    break
        finally:
            state.bus.unsubscribe(run_id, q)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/upload", response_model=RunSummary, status_code=202)
async def upload_artifact(request: Request, file: UploadFile = File(...)) -> RunSummary:
    if file.size is not None and file.size > state.cfg.max_upload_bytes:
        raise HTTPException(status_code=413, detail="upload exceeds 25 MB limit")
    data = await file.read(state.cfg.max_upload_bytes + 1)
    if len(data) > state.cfg.max_upload_bytes:
        raise HTTPException(status_code=413, detail="upload exceeds 25 MB limit")
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    _ = _client_ip(request)
    return await state.orchestrator.create_run(file.filename or "artifact.bin", data, "upload")


@app.post("/api/demo/{fixture}", response_model=RunSummary, status_code=202)
async def run_demo_fixture(fixture: str, request: Request) -> RunSummary:
    key = fixture.removesuffix(".pdf").removesuffix(".zip")
    if key not in FIXTURES:
        raise HTTPException(status_code=404, detail="unknown fixture")
    if not state.orchestrator.check_cooldown(_client_ip(request)):
        raise HTTPException(status_code=429, detail="5s cooldown between demo triggers")
    filename = FIXTURES[key][0]
    path = FIXTURE_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=503, detail="demo fixture not built")
    return await state.orchestrator.create_run(filename, path.read_bytes(), "fixture")


@app.post("/api/sync-box")
async def sync_box(request: Request) -> dict[str, Any]:
    if not state.cfg.is_sprites:
        return {"synced": 0, "runs": [], "reason": "local_mode"}
    if not state.orchestrator.check_cooldown(_client_ip(request)):
        raise HTTPException(status_code=429, detail="5s cooldown between sync triggers")
    existing = await state.db.list_runs(limit=500)
    processed = {r.box_file_id for r in existing if r.box_file_id}
    runs: list[RunSummary] = []
    try:
        files = await state.box.list_inbox_files()
    except Exception as exc:
        return JSONResponse(status_code=502, content={"error": f"box_inbox_unavailable: {exc}"})
    for entry in files:
        fid = str(entry.get("id", ""))
        name = str(entry.get("name", ""))
        size = int(entry.get("size", 0))
        if not fid or fid in processed or size > state.cfg.max_upload_bytes:
            continue
        try:
            data = await state.box.download_file(fid)
        except Exception:
            continue
        if len(data) <= state.cfg.max_upload_bytes:
            runs.append(await state.orchestrator.create_run(name, data, "box", box_file_id=fid))
    return {"synced": len(runs), "runs": [r.model_dump() for r in runs]}


# Static Vite UI (built into control/ui/dist)
if UI_DIST.is_dir():
    assets = UI_DIST / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_ui(full_path: str):
        candidate = (UI_DIST / full_path).resolve()
        if full_path and candidate.is_file() and str(candidate).startswith(str(UI_DIST.resolve())):
            return FileResponse(candidate)
        return FileResponse(UI_DIST / "index.html")
