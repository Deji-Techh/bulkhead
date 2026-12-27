import { useRef, useState } from "react";
import type { RunSummary, Verdict } from "../types";

const VERDICT_COLOR: Record<Verdict, string> = {
  CLEAN: "var(--signal-emerald)",
  SUSPICIOUS: "var(--signal-amber)",
  HOSTILE: "var(--signal-orange)",
};

const SOURCE_STAMP: Record<string, string> = {
  box: "BX",
  fixture: "FX",
  upload: "UP",
};

function relativeTime(iso: string): string {
  const diff = Math.max(0, Date.now() - new Date(iso).getTime());
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "NOW";
  if (mins < 60) return `${mins}M`;
  return `${Math.floor(mins / 60)}H`;
}

interface Props {
  runs: RunSummary[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onUpload: (file: File) => void;
  onSyncBox: () => void;
  busy: boolean;
}

export function QuarantineQueue({ runs, selectedId, onSelect, onUpload, onSyncBox, busy }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  return (
    <aside
      data-tour="queue"
      className="w-full md:w-[280px] shrink-0 border-r hairline surface-panel flex flex-col min-h-0"
    >
      <div className="h-10 shrink-0 border-b hairline px-3 flex items-center justify-between gap-2">
        <span className="section-label truncate">QUARANTINE QUEUE</span>
        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={onSyncBox}
            disabled={busy}
            className="micro-label px-2 py-1 border hairline rounded-[2px] bg-transparent cursor-pointer disabled:opacity-40 md:hidden"
          >
            SYNC
          </button>
          <button
            type="button"
            onClick={() => inputRef.current?.click()}
            disabled={busy}
            className="micro-label px-2 py-1 border hairline rounded-[2px] bg-transparent cursor-pointer disabled:opacity-40 md:hidden"
          >
            UPLOAD
          </button>
          <span className="font-mono-tech text-[10px] px-1.5 py-0.5 border hairline rounded-[2px] hidden md:inline">
            /Bulkhead-Inbox
          </span>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto queue-scroll min-h-0">
        {runs.length === 0 && (
          <div className="p-4 micro-label leading-relaxed">
            NO ARTIFACTS IN QUARANTINE.
            <br />
            TRIGGER A DEMO PAYLOAD OR ARM A FILE BELOW.
          </div>
        )}
        {runs.map((run) => {
          const active = run.id === selectedId;
          const riskColor = run.verdict ? VERDICT_COLOR[run.verdict] : "var(--border-seam)";
          return (
            <button
              key={run.id}
              type="button"
              data-run-id={run.id}
              data-selected={active ? "true" : "false"}
              onClick={() => onSelect(run.id)}
              className="w-full text-left px-3 py-2.5 border-b hairline cursor-pointer transition-colors duration-150"
              style={{
                background: active ? "var(--bg-panel-hover)" : "transparent",
                boxShadow: active ? "inset 2px 0 0 var(--signal-orange)" : "inset 2px 0 0 transparent",
              }}
              onMouseEnter={(e) => {
                if (!active) e.currentTarget.style.background = "var(--bg-panel-hover)";
              }}
              onMouseLeave={(e) => {
                if (!active) e.currentTarget.style.background = "transparent";
              }}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    className="font-mono-tech text-[9px] px-1 py-[2px] border hairline rounded-[1px] shrink-0"
                    style={{ color: run.verdict ? riskColor : "var(--ink-muted)" }}
                    title={`source: ${run.source}`}
                  >
                    {SOURCE_STAMP[run.source] ?? "??"}
                  </span>
                  <span className="font-mono-tech text-[11px] truncate font-medium">{run.filename}</span>
                </div>
                {run.verdict && (
                  <span
                    className="font-mono-tech text-[9px] font-semibold tracking-[0.08em] shrink-0"
                    style={{ color: riskColor }}
                  >
                    {run.verdict}
                  </span>
                )}
              </div>
              <div className="mt-1.5 flex items-center justify-between font-mono-tech text-[10px]" style={{ color: "var(--ink-muted)" }}>
                <span>{run.sha256.slice(0, 12)}…</span>
                <span className="flex items-center gap-2">
                  <span>{relativeTime(run.created_at)}</span>
                  <span>{run.rollback_ms !== null ? `↺ ${run.rollback_ms}ms` : run.status}</span>
                </span>
              </div>
              <div className="mt-1.5 h-[2px] w-full" style={{ background: "var(--border-seam)" }}>
                <div
                  className="h-full transition-[width] duration-300"
                  style={{
                    width: `${run.verdict ? Math.max(4, run.risk_score) : 0}%`,
                    background: riskColor,
                    transitionTimingFunction: "var(--ease-mech)",
                  }}
                />
              </div>
            </button>
          );
        })}
      </div>

      <div
        className="shrink-0 border-t hairline p-3 cursor-pointer transition-colors duration-150"
        style={{ background: dragging ? "var(--signal-orange-dim)" : "var(--bg-panel)" }}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          const file = e.dataTransfer.files?.[0];
          if (file && !busy) onUpload(file);
        }}
        onClick={() => !busy && inputRef.current?.click()}
      >
        <div className="border border-dashed hairline rounded-[2px] px-3 py-3 text-center">
          <div className="section-label" style={{ color: dragging ? "var(--signal-orange)" : "var(--ink-secondary)" }}>
            {dragging ? "RELEASE TO DETONATE" : "ARM ARTIFACT · DROP OR CLICK"}
          </div>
          <div className="font-mono-tech text-[10px] mt-1.5" style={{ color: "var(--ink-muted)" }}>
            MAX 25MB · PDF / ZIP / PY / SH
          </div>
        </div>
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.zip,.py,.sh"
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) onUpload(file);
            e.target.value = "";
          }}
        />
      </div>
    </aside>
  );
}
