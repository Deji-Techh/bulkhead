import type { FilesystemDiff } from "../types";

export type SnapshotMode = "T-0" | "T+1" | "T+2";

const POSITIONS: { key: SnapshotMode; label: string }[] = [
  { key: "T-0", label: "T-0 BASELINE" },
  { key: "T+1", label: "T+1 DIRTY" },
  { key: "T+2", label: "T+2 POST-ROLLBACK" },
];

export function TimeTravelScrubber({
  value,
  onChange,
  diff,
  baselineHash,
}: {
  value: SnapshotMode;
  onChange: (mode: SnapshotMode) => void;
  diff: FilesystemDiff | null;
  baselineHash: string | null;
}) {
  const activeIdx = POSITIONS.findIndex((p) => p.key === value);
  const hash =
    value === "T-0"
      ? diff?.baseline_hash ?? baselineHash
      : value === "T+1"
        ? diff?.dirty_hash
        : diff?.post_rollback_hash ?? baselineHash;
  const equal = !!diff && diff.baseline_hash === diff.post_rollback_hash;

  return (
    <div data-tour="scrubber" className="shrink-0 border-t hairline-chamber" style={{ background: "var(--bg-chamber-elevated)" }}>
      <div className="relative flex items-stretch border-b hairline-chamber">
        {POSITIONS.map((pos, idx) => {
          const active = value === pos.key;
          return (
            <button
              key={pos.key}
              type="button"
              onClick={() => onChange(pos.key)}
              className="flex-1 relative py-2 px-3 flex items-center gap-2 bg-transparent border-none cursor-pointer"
              style={{ color: active ? "var(--signal-orange)" : "var(--chamber-muted)" }}
            >
              {idx > 0 && (
                <span
                  className="absolute left-0 top-1.5 bottom-1.5 w-[1px]"
                  style={{ background: "var(--border-chamber)" }}
                />
              )}
              <span className="led" style={{ background: active ? "var(--signal-orange)" : "var(--border-chamber)" }} />
              <span className="micro-label" style={{ color: "inherit" }}>{pos.label}</span>
            </button>
          );
        })}
        {/* 3-position mechanical switch indicator */}
        <span
          className="absolute bottom-0 left-0 h-[2px] w-1/3 transition-[left] duration-[180ms]"
          style={{ left: `${activeIdx * (100 / 3)}%`, background: "var(--signal-orange)", transitionTimingFunction: "var(--ease-mech)" }}
        />
      </div>
      <div className="px-3 py-1.5 flex items-center justify-between gap-4 font-mono-tech text-[10px]">
        <span className="truncate" style={{ color: "var(--chamber-ink)" }}>
          SHA-256 TREE: {hash ? `${hash.slice(0, 32)}…` : "AWAITING SNAPSHOT"}
        </span>
        {value === "T+2" && diff && (
          <span className="shrink-0" style={{ color: equal ? "var(--signal-emerald)" : "var(--signal-orange)" }}>
            {equal ? "T-0 = T+2 · 0B PERSISTED · PASS" : "ROLLBACK MISMATCH"}
          </span>
        )}
        {value === "T+1" && diff && (
          <span className="shrink-0" style={{ color: "var(--signal-amber)" }}>
            {diff.added_files.length + diff.modified_files.length} CHANGED PATHS
          </span>
        )}
        {value === "T-0" && <span className="shrink-0" style={{ color: "var(--chamber-muted)" }}>GOLDEN {baselineHash ? "READY" : "—"}</span>}
      </div>
    </div>
  );
}
