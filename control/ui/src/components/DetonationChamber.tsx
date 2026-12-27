import { useEffect, useRef, useState } from "react";
import type { FilesystemDiff, TelemetryEvent } from "../types";
import { TimeTravelScrubber, type SnapshotMode } from "./TimeTravelScrubber";

const SEVERITY_COLOR: Record<string, string> = {
  HOSTILE: "#FF4D00",
  WARN: "#F59E0B",
  OK: "#10B981",
  INFO: "#3B4250",
};

const TEXT_COLOR: Record<string, string> = {
  HOSTILE: "#FF4D00",
  WARN: "#F59E0B",
  OK: "#10B981",
  INFO: "#A2A8B8",
};

const PHASE_LIMIT: Record<SnapshotMode, string[] | null> = {
  "T-0": ["INTAKE", "SNAPSHOT"],
  "T+1": ["INTAKE", "SNAPSHOT", "DETONATE", "AUDIT"],
  "T+2": null,
};

type LogFilter = "ALL" | "HOSTILE" | "EGRESS";

interface Props {
  events: TelemetryEvent[];
  diff: FilesystemDiff | null;
  snapshotMode: SnapshotMode;
  onSnapshotMode: (mode: SnapshotMode) => void;
  checkpointId: string;
  modeLabel: string;
}

export function DetonationChamber({
  events,
  diff,
  snapshotMode,
  onSnapshotMode,
  checkpointId,
  modeLabel,
}: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const [filter, setFilter] = useState<LogFilter>("ALL");
  const [follow, setFollow] = useState(true);

  const allowed = PHASE_LIMIT[snapshotMode];
  const phaseVisible = allowed ? events.filter((e) => allowed.includes(e.phase)) : events;
  const visible = phaseVisible.filter((ev) =>
    filter === "ALL" || (filter === "HOSTILE" ? ev.severity === "HOSTILE" : ev.layer === "EGRESS")
  );

  useEffect(() => {
    if (follow) bottomRef.current?.scrollIntoView({ behavior: "auto" });
  }, [visible.length, follow]);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    if (distance > 24 && follow) setFollow(false);
  };

  return (
    <section
      data-tour="chamber"
      className="flex-1 min-w-0 flex flex-col min-h-0 border-r hairline-chamber"
      style={{ background: "var(--bg-chamber)", color: "var(--chamber-ink)" }}
    >
      <div
        className="h-10 shrink-0 border-b hairline-chamber px-2.5 md:px-3 flex items-center gap-2 md:gap-4 overflow-hidden whitespace-nowrap font-mono-tech text-[10px] uppercase tracking-[0.06em] md:tracking-[0.1em]"
        style={{ background: "var(--bg-chamber-elevated)" }}
      >
        <span className="hidden md:inline" style={{ color: "var(--chamber-ink)" }}>SPRITE-02 // bulkhead-chamber</span>
        <span className="md:hidden" style={{ color: "var(--chamber-ink)" }}>CHAMBER</span>
        <span className="hidden md:inline" style={{ color: "var(--signal-orange)" }}>EGRESS: DENY-ALL</span>
        <span className="md:hidden" style={{ color: "var(--signal-orange)" }}>DENY-ALL</span>
        <span style={{ color: "var(--signal-emerald)" }}>SECRETS: 0</span>
        <span className="hidden sm:inline" style={{ color: "var(--chamber-muted)" }}>CKPT: {checkpointId}</span>

        <div className="ml-auto hidden md:flex items-center gap-1 shrink-0">
          {(["ALL", "HOSTILE", "EGRESS"] as LogFilter[]).map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              className="px-1.5 py-0.5 border rounded-[2px] bg-transparent cursor-pointer micro-label transition-colors duration-150"
              style={{
                borderColor: filter === f ? "var(--signal-orange)" : "var(--border-chamber)",
                color: filter === f ? "var(--signal-orange)" : "var(--chamber-muted)",
              }}
            >
              {f}
            </button>
          ))}
          <button
            type="button"
            onClick={() => {
              const next = !follow;
              setFollow(next);
              if (next) bottomRef.current?.scrollIntoView({ behavior: "auto" });
            }}
            className="px-1.5 py-0.5 border hairline-chamber rounded-[2px] bg-transparent cursor-pointer micro-label ml-1"
            style={{ color: follow ? "var(--signal-emerald)" : "var(--chamber-muted)" }}
            title="Auto-follow live telemetry"
          >
            {follow ? "FOLLOW" : "PAUSED"}
          </button>
        </div>
      </div>

      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto terminal-scroll min-h-0 m-[6px] p-2.5 md:p-3 font-mono-tech text-[11px] md:text-[12px] leading-[1.65] chamber-well"
      >
        {visible.length === 0 ? (
          <div style={{ color: "var(--chamber-muted)" }}>
            <div className="flex items-center gap-2 mb-2">
              <span className="led" style={{ background: "var(--signal-orange)" }} />
              <span style={{ color: "var(--chamber-ink)" }}>CHAMBER SEALED · {modeLabel}</span>
            </div>
            <div>0 CREDENTIALS MOUNTED · DENY-ALL EGRESS · GOLDEN CKPT {checkpointId}</div>
            <div>AWAITING ARTIFACT FROM /Bulkhead-Inbox OR LOCAL QUEUE</div>
            {filter !== "ALL" && <div className="mt-2">NO EVENTS MATCH FILTER: {filter}</div>}
          </div>
        ) : (
          visible.map((ev, idx) => {
            const stamp = new Date(ev.ts_ms).toISOString().slice(11, 23);
            return (
              <div
                key={ev.id ?? `${ev.run_id}-${idx}`}
                className="flex items-start border-l-2 py-[1px]"
                style={{ borderColor: SEVERITY_COLOR[ev.severity] ?? "var(--border-chamber)" }}
              >
                <span className="w-[86px] shrink-0 pl-2" style={{ color: "var(--chamber-muted)" }}>{stamp}</span>
                <span className="w-[142px] shrink-0" style={{ color: "var(--chamber-muted)" }}>
                  [{ev.phase}/{ev.layer}]
                </span>
                <span className="min-w-0 break-words" style={{ color: TEXT_COLOR[ev.severity] ?? "var(--chamber-ink)" }}>
                  {ev.message}
                </span>
              </div>
            );
          })
        )}
        <div ref={bottomRef} />
      </div>

      <TimeTravelScrubber
        value={snapshotMode}
        onChange={onSnapshotMode}
        diff={diff}
        baselineHash={diff?.baseline_hash ?? null}
      />
    </section>
  );
}
