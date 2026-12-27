import { useEffect, useState } from "react";
import type { Phase, RunStatus, TelemetryEvent } from "../types";

const STAGES: { phase: Phase; label: string }[] = [
  { phase: "INTAKE", label: "01 INTAKE" },
  { phase: "SNAPSHOT", label: "02 SNAPSHOT" },
  { phase: "DETONATE", label: "03 DETONATE" },
  { phase: "AUDIT", label: "04 AUDIT" },
  { phase: "REWIND", label: "05 REWIND" },
];

const ACTIVE_PHASE: Record<RunStatus, Phase | null> = {
  QUEUED: "INTAKE",
  SNAPSHOT: "SNAPSHOT",
  DETONATING: "DETONATE",
  AUDITING: "AUDIT",
  ROLLING_BACK: "REWIND",
  COMPLETE: null,
  ERROR: null,
};

export function PipelineRail({ status, events }: { status: RunStatus | "IDLE"; events: TelemetryEvent[] }) {
  const active = status === "IDLE" ? null : ACTIVE_PHASE[status];
  const activeIndex = active ? STAGES.findIndex((s) => s.phase === active) : -1;
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => setNow(Date.now()), 100);
    return () => window.clearInterval(timer);
  }, [active]);

  const starts = new Map<Phase, number>();
  let rollbackMs: number | undefined;
  for (const { phase, layer, message, ts_ms } of events) {
    if (!starts.has(phase)) starts.set(phase, ts_ms);
    if (phase === "REWIND" && layer === "VERIFY" && message.startsWith("rollback ")) {
      const m = message.match(/rollback\s+(\d+)ms/);
      if (m) rollbackMs = Number(m[1]);
    }
  }

  const timings = new Map<Phase, number>();
  for (let i = 0; i < STAGES.length; i++) {
    const start = starts.get(STAGES[i].phase);
    const nextStart = i + 1 < STAGES.length ? starts.get(STAGES[i + 1].phase) : undefined;
    if (start === undefined) continue;
    if (STAGES[i].phase === "REWIND" && rollbackMs !== undefined) {
      timings.set("REWIND", rollbackMs);
    } else if (nextStart !== undefined) {
      timings.set(STAGES[i].phase, Math.max(0, nextStart - start));
    } else if (status === "COMPLETE") {
      timings.set(STAGES[i].phase, 0);
    }
  }

  return (
    <div data-tour="rail" className="h-9 shrink-0 border-b hairline surface-chassis flex items-stretch">
      {STAGES.map((stage, idx) => {
        const isActive = activeIndex === idx;
        const isDone = status === "COMPLETE" && (activeIndex < idx || activeIndex === -1);
        const isHalt = status === "ERROR" && idx === Math.max(0, activeIndex);
        const ms = timings.get(stage.phase);
        const live = isActive && starts.has(stage.phase) ? Math.max(0, now - (starts.get(stage.phase) ?? now)) : null;
        const labelColor = isHalt || isActive ? "var(--signal-orange)" : isDone ? "var(--signal-emerald)" : "var(--ink-muted)";
        return (
          <div
            key={stage.phase}
            className="flex-1 min-w-0 relative flex flex-col md:flex-row items-start md:items-center justify-center gap-0.5 md:gap-2 px-1.5 md:px-3"
            style={idx > 0 ? { boxShadow: "inset 1px 0 0 var(--border-seam)" } : undefined}
          >
            <span className="micro-label" style={{ color: labelColor }}>
              {stage.label}
            </span>
            {live !== null && (
              <span className="font-mono-tech text-[10px]" style={{ color: "var(--signal-orange)" }}>
                +{live}ms
              </span>
            )}
            {isHalt && (
              <span className="font-mono-tech text-[10px] font-semibold" style={{ color: "var(--signal-orange)" }}>
                HALT
              </span>
            )}
            {ms !== undefined && isDone && (
              <span className="font-mono-tech text-[10px]" style={{ color: "var(--signal-emerald)" }}>
                {ms}ms
              </span>
            )}
            {isActive && (
              <span
                className="absolute bottom-0 left-0 right-0 h-[2px]"
                style={{ background: "var(--signal-orange)" }}
              />
            )}
          </div>
        );
      })}
    </div>
  );
}
