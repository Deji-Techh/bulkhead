"""Shared Pydantic models — field names must stay 100% identical to control/ui/src/types.ts."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

RunStatus = Literal[
    "QUEUED", "SNAPSHOT", "DETONATING", "AUDITING", "ROLLING_BACK", "COMPLETE", "ERROR"
]
Verdict = Literal["CLEAN", "SUSPICIOUS", "HOSTILE"]
Severity = Literal["INFO", "WARN", "HOSTILE", "OK"]
Phase = Literal["INTAKE", "SNAPSHOT", "DETONATE", "AUDIT", "REWIND"]
Layer = Literal["CONTROL", "SNAP", "PULL", "STATIC", "CANARY", "EXEC", "EGRESS", "REWIND", "VERIFY"]
RunSource = Literal["box", "fixture", "upload"]


class RunSummary(BaseModel):
    id: str
    filename: str
    sha256: str
    size_bytes: int
    source: RunSource
    box_file_id: str | None = None
    status: RunStatus
    verdict: Verdict | None = None
    risk_score: int = 0
    checkpoint_id: str | None = None
    rollback_ms: int | None = None
    verified_clean: bool = False
    box_dossier_url: str | None = None
    created_at: str


class TelemetryEvent(BaseModel):
    id: int | None = None
    run_id: str
    ts_ms: int
    phase: Phase
    layer: Layer
    severity: Severity
    message: str
    raw_json: dict | None = None


class EgressAuditEntry(BaseModel):
    domain: str
    action: Literal["denied", "allowed"]
    reason: str
    timestamp: str


class FilesystemDiff(BaseModel):
    run_id: str
    baseline_hash: str
    dirty_hash: str
    post_rollback_hash: str
    added_files: list[str] = Field(default_factory=list)
    modified_files: list[str] = Field(default_factory=list)
    egress_blocked: list[EgressAuditEntry] = Field(default_factory=list)
    env_secrets_exposed: int = 0
    dossier_markdown: str = ""


class RunDetail(BaseModel):
    run: RunSummary
    events: list[TelemetryEvent]
    diff: FilesystemDiff | None = None


class ChamberSignals(BaseModel):
    egress_attempts: list[str] = Field(default_factory=list)
    unauthorized_writes: list[str] = Field(default_factory=list)
    prompt_injection: list[str] = Field(default_factory=list)
    pdf_actions: list[str] = Field(default_factory=list)
    zip_hazards: list[str] = Field(default_factory=list)
    magic_mismatch: bool = False
    env_probing: list[str] = Field(default_factory=list)
    timed_out: bool = False


class ChamberReport(BaseModel):
    run_id: str = ""
    signals: ChamberSignals = Field(default_factory=ChamberSignals)
    env_secrets_exposed: int = 0
    baseline_hash: str = ""
    dirty_hash: str = ""
    added_files: list[str] = Field(default_factory=list)
    modified_files: list[str] = Field(default_factory=list)
    sha256: str = ""
    mime: str = ""
    duration_ms: int = 0
    error: str | None = None
