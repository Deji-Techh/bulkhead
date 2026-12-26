export type RunStatus =
  | "QUEUED"
  | "SNAPSHOT"
  | "DETONATING"
  | "AUDITING"
  | "ROLLING_BACK"
  | "COMPLETE"
  | "ERROR";

export type Verdict = "CLEAN" | "SUSPICIOUS" | "HOSTILE";
export type Severity = "INFO" | "WARN" | "HOSTILE" | "OK";

export interface RunSummary {
  id: string;
  filename: string;
  sha256: string;
  size_bytes: number;
  source: "box" | "fixture" | "upload";
  box_file_id: string | null;
  status: RunStatus;
  verdict: Verdict | null;
  risk_score: number;
  checkpoint_id: string | null;
  rollback_ms: number | null;
  verified_clean: boolean;
  box_dossier_url: string | null;
  created_at: string; // ISO-8601 UTC
}

export interface TelemetryEvent {
  id?: number;
  run_id: string;
  ts_ms: number;
  phase: "INTAKE" | "SNAPSHOT" | "DETONATE" | "AUDIT" | "REWIND";
  layer: "CONTROL" | "SNAP" | "PULL" | "STATIC" | "CANARY" | "EXEC" | "EGRESS" | "REWIND" | "VERIFY";
  severity: Severity;
  message: string;
  raw_json?: Record<string, unknown> | null;
}

export interface EgressAuditEntry {
  domain: string;
  action: "denied" | "allowed";
  reason: string;
  timestamp: string;
}

export interface FilesystemDiff {
  run_id: string;
  baseline_hash: string;
  dirty_hash: string;
  post_rollback_hash: string;
  added_files: string[];
  modified_files: string[];
  egress_blocked: EgressAuditEntry[];
  env_secrets_exposed: number;
  dossier_markdown: string;
}

export interface RunDetail {
  run: RunSummary;
  events: TelemetryEvent[];
  diff: FilesystemDiff | null;
}

export type Phase = TelemetryEvent["phase"];

export interface SignalBreakdown {
  signal: string;
  points: number;
  detail: string;
}

export interface StatusPayload {
  mode: string;
  control_sprite: string;
  chamber_sprite: string;
  checkpoint_id: string;
  egress_policy: string;
  env_secrets_exposed: number;
  neutralized: number;
  box_connection: boolean;
  openrouter_connection: boolean;
  unit: string;
}

export interface FixtureOption {
  key: string;
  filename: string;
  label: string;
  expected: string;
}
