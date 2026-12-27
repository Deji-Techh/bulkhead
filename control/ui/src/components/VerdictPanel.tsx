import { useState } from "react";
import type { FilesystemDiff, RunSummary, SignalBreakdown, Verdict } from "../types";

const VERDICT_COLOR: Record<Verdict, string> = {
  CLEAN: "var(--signal-emerald)",
  SUSPICIOUS: "var(--signal-amber)",
  HOSTILE: "var(--signal-orange)",
};

const SIGNALS: { key: string; short: string; label: string }[] = [
  { key: "egress_blocked", short: "EGR", label: "Egress blocked by policy" },
  { key: "unauthorized_write", short: "WRT", label: "Write outside quarantine" },
  { key: "prompt_injection", short: "INJ", label: "Prompt-injection canary" },
  { key: "pdf_action", short: "PDF", label: "PDF active content" },
  { key: "zip_hazard", short: "ZIP", label: "ZIP traversal / bomb" },
  { key: "magic_mismatch", short: "MAG", label: "Magic bytes spoofing" },
  { key: "env_probing", short: "ENV", label: "Environment secret probe" },
  { key: "timeout", short: "TMO", label: "Detonation timeout" },
];

function inline(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code key={i} className="font-mono-tech text-[10px] px-1 border hairline rounded-[2px]">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={i}>{part}</span>;
  });
}

function MarkdownView({ markdown }: { markdown: string }) {
  const lines = markdown.split("\n");
  return (
    <div className="dossier-body space-y-2 text-[12px] leading-[1.65]" style={{ color: "var(--ink-secondary)" }}>
      {lines.map((line, idx) => {
        const trimmed = line.trim();
        if (!trimmed) return <div key={idx} className="h-1" />;
        if (trimmed.startsWith("# ")) {
          return <div key={idx} className="text-[12px]" style={{ color: "var(--ink-primary)" }}>{inline(trimmed.slice(2))}</div>;
        }
        if (trimmed.startsWith("## ")) {
          return (
            <div key={idx} className="micro-label pt-2 border-t hairline" style={{ color: "var(--ink-primary)" }}>
              {trimmed.slice(3)}
            </div>
          );
        }
        if (trimmed.startsWith("- ")) {
          return <div key={idx} className="pl-3">· {inline(trimmed.slice(2))}</div>;
        }
        return <div key={idx}>{inline(trimmed)}</div>;
      })}
    </div>
  );
}

interface Props {
  run: RunSummary | null;
  diff: FilesystemDiff | null;
  breakdown: SignalBreakdown[];
  checkpointId: string;
  mode: string;
}

export function VerdictPanel({ run, diff, breakdown, checkpointId, mode }: Props) {
  const [tab, setTab] = useState<"DOSSIER" | "DISK DIFF">("DOSSIER");
  const color = run?.verdict ? VERDICT_COLOR[run.verdict] : "var(--ink-muted)";
  const score = run?.risk_score ?? 0;
  const fired = new Map(breakdown.map((b) => [b.signal, b]));
  const domains = Array.from(new Set((diff?.egress_blocked ?? []).map((e) => e.domain))).sort();
  const persisted = !!diff && diff.baseline_hash === diff.post_rollback_hash;

  return (
    <aside data-tour="verdict" className="w-full md:w-[360px] shrink-0 surface-panel flex flex-col min-h-0">
      <div className="shrink-0 border-b hairline px-4 py-3">
        <div className="flex items-center justify-between">
          <span className="section-label">DETERMINISTIC VERDICT</span>
          <span className="micro-label">{mode}</span>
        </div>
        <div className="mt-2.5 flex items-baseline gap-2.5">
          <span className="verdict-numeral" style={{ color }}>{run?.verdict ?? "PENDING"}</span>
          {run?.verdict && (
            <span className="font-mono-tech text-[13px] font-semibold" style={{ color }}>
              {score}<span style={{ color: "var(--ink-muted)", fontWeight: 400 }}>/100</span>
            </span>
          )}
        </div>

        {/* 0-100 scale with deterministic verdict thresholds at 25 and 60 */}
        <div className="mt-2.5 relative h-[3px] w-full" style={{ background: "var(--border-seam)" }}>
          <div
            className="absolute left-0 top-0 h-full transition-[width] duration-300"
            style={{ width: `${score}%`, background: color, transitionTimingFunction: "var(--ease-mech)" }}
          />
          {[25, 60].map((mark) => (
            <span
              key={mark}
              className="absolute top-[-2px] h-[7px] w-[1px]"
              style={{ left: `${mark}%`, background: "var(--ink-primary)" }}
            />
          ))}
        </div>
        <div className="mt-1 flex justify-between font-mono-tech text-[9px]" style={{ color: "var(--ink-muted)" }}>
          <span>0</span>
          <span>SUSPICIOUS 25</span>
          <span>HOSTILE 60</span>
          <span>100</span>
        </div>
      </div>

      {/* 8 deterministic signal latches — one per scoring rule */}
      <div className="shrink-0 border-b hairline px-4 py-2.5">
        <div className="flex items-center justify-between mb-2">
          <span className="micro-label">SIGNAL LATCHES · {fired.size}/8</span>
          <span className="font-mono-tech text-[9px]" style={{ color: "var(--ink-muted)" }}>
            CODE-COMPUTED
          </span>
        </div>
        <div className="grid grid-cols-8 gap-1 p-[3px] rounded-[2px]" style={{ background: "var(--bg-chamber)" }}>
          {SIGNALS.map((sig) => {
            const hit = fired.get(sig.key);
            return (
              <div key={sig.key} title={`${sig.label}${hit ? ` (+${hit.points})` : " (clear)"}`}>
                <div
                  className="h-[10px] rounded-[1px] transition-colors duration-200"
                  style={{ background: hit ? "var(--signal-orange)" : "var(--border-chamber)" }}
                />
                <div
                  className="mt-1 text-center font-mono-tech text-[8px] tracking-[0.04em]"
                  style={{ color: hit ? "var(--ink-primary)" : "var(--ink-muted)" }}
                >
                  {sig.short}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Seal Ledger — zero-trust hardware proof */}
      <div className="shrink-0 border-b hairline px-4 py-3" style={{ background: "var(--bg-panel-hover)" }}>
        <div className="section-label mb-2">SEAL LEDGER</div>
        <div className="grid grid-cols-2 gap-x-3 gap-y-2 font-mono-tech text-[10px]">
          <div className="flex items-center gap-2">
            <span className="led" style={{ background: "var(--signal-emerald)" }} />
            <span style={{ color: "var(--ink-muted)" }}>CHAMBER SECRETS</span>
            <span className="ml-auto font-semibold">{diff?.env_secrets_exposed ?? 0}</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="led" style={{ background: "var(--signal-orange)" }} />
            <span style={{ color: "var(--ink-muted)" }}>EGRESS</span>
            <span className="ml-auto font-semibold">DENY-ALL</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="led" style={{ background: "var(--ink-secondary)" }} />
            <span style={{ color: "var(--ink-muted)" }}>BOX GRANT</span>
            <span className="ml-auto font-semibold">READ + UPLOAD</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="led" style={{ background: "var(--signal-emerald)" }} />
            <span style={{ color: "var(--ink-muted)" }}>CKPT</span>
            <span className="ml-auto font-semibold">{checkpointId}</span>
          </div>
        </div>
        <div className="mt-2.5 pt-2 border-t hairline">
          <div className="micro-label mb-1">BLOCKED DOMAINS · FLY EGRESS AUDIT</div>
          <div className="font-mono-tech text-[10px] leading-relaxed break-all" style={{ color: "var(--signal-orange)" }}>
            {domains.length > 0 ? domains.join(", ") : "NONE OBSERVED"}
          </div>
        </div>
      </div>

      <div className="h-9 shrink-0 border-b hairline flex items-stretch">
        {(["DOSSIER", "DISK DIFF"] as const).map((name) => (
          <button
            key={name}
            type="button"
            onClick={() => setTab(name)}
            className="flex-1 relative bg-transparent border-none cursor-pointer micro-label"
            style={{ color: tab === name ? "var(--ink-primary)" : "var(--ink-muted)" }}
          >
            {name}
            {tab === name && (
              <span
                className="absolute bottom-0 left-0 right-0 h-[2px]"
                style={{ background: "var(--signal-orange)" }}
              />
            )}
          </button>
        ))}
      </div>

      <div className="flex-1 overflow-y-auto queue-scroll min-h-0 p-4">
        {tab === "DOSSIER" ? (
          diff?.dossier_markdown ? (
            <>
              <MarkdownView markdown={diff.dossier_markdown} />
              {run?.box_dossier_url && (
                <a
                  href={run.box_dossier_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-block mt-4 font-mono-tech text-[10px] uppercase tracking-[0.12em] underline"
                  style={{ color: "var(--signal-orange)" }}
                >
                  OPEN IN BOX ↗
                </a>
              )}
            </>
          ) : (
            <div className="micro-label leading-relaxed">FORENSIC DOSSIER WILL APPEAR AFTER DETONATION.</div>
          )
        ) : (
          <div className="font-mono-tech text-[10px] space-y-3">
            {!diff ? (
              <div className="micro-label">NO FILESYSTEM DIFF AVAILABLE.</div>
            ) : (
              <>
                <div className="flex justify-between border-b hairline pb-2">
                  <span style={{ color: "var(--ink-muted)" }}>T-0 BASELINE</span>
                  <span className="truncate ml-2">{diff.baseline_hash.slice(0, 24)}…</span>
                </div>
                <div className="flex justify-between border-b hairline pb-2">
                  <span style={{ color: "var(--signal-amber)" }}>T+1 DIRTY</span>
                  <span className="truncate ml-2">{diff.dirty_hash.slice(0, 24)}…</span>
                </div>
                <div className="flex justify-between border-b hairline pb-2">
                  <span style={{ color: "var(--signal-emerald)" }}>T+2 POST-ROLLBACK</span>
                  <span className="truncate ml-2">{diff.post_rollback_hash.slice(0, 24)}…</span>
                </div>
                <div className="micro-label pt-1">ADDED FILES ({diff.added_files.length})</div>
                {diff.added_files.length === 0 && <div style={{ color: "var(--ink-muted)" }}>NONE</div>}
                {diff.added_files.map((p) => (
                  <div key={p} className="break-all" style={{ color: "var(--signal-orange)" }}>+ {p}</div>
                ))}
                <div className="micro-label pt-1">MODIFIED FILES ({diff.modified_files.length})</div>
                {diff.modified_files.length === 0 && <div style={{ color: "var(--ink-muted)" }}>NONE</div>}
                {diff.modified_files.map((p) => (
                  <div key={p} className="break-all" style={{ color: "var(--signal-amber)" }}>~ {p}</div>
                ))}
                <div
                  className="pt-3 border-t hairline font-semibold"
                  style={{ color: persisted ? "var(--signal-emerald)" : "var(--signal-orange)" }}
                >
                  {persisted ? "0B PERSISTED AFTER REWIND" : "ROLLBACK MISMATCH"}
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
