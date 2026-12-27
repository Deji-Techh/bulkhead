import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";

interface TourStep {
  anchor: string;
  label: string;
  title: string;
  body: string;
  proof: string;
}

const STEPS: TourStep[] = [
  {
    anchor: "topbar",
    label: "SPRITE-01 · CONTROL",
    title: "THE CONTROL PLANE",
    body: "bulkhead-control is the only public service (:8080). It holds a token pinned solely to bulkhead-chamber, schedules detonations under a single-flight lock, and enforces a 5s per-IP cooldown. RUN DEMO PAYLOAD fires one of three safe adversarial fixtures; UPLOAD submits your own artifact.",
    proof: "PUBLIC :8080 · CHAMBER-PINNED TOKEN",
  },
  {
    anchor: "rail",
    label: "STATE MACHINE",
    title: "FIVE STAGES, REAL TIMINGS",
    body: "INTAKE → SNAPSHOT → DETONATE → AUDIT → REWIND. The safety-orange bar marks the active stage; completed stages report exact millisecond durations measured from the live run, not estimates.",
    proof: "INTAKE / SNAPSHOT / DETONATE / AUDIT / REWIND",
  },
  {
    anchor: "queue",
    label: "LEFT · INTAKE",
    title: "QUARANTINE QUEUE",
    body: "SQLite-backed run ledger on Sprite-01 with SHA-256 hashes and verdicts. SYNC BOX pulls files from /Bulkhead-Inbox through Fly's credential-free Box Connector — no Box key exists on disk or in environment variables.",
    proof: "BOX CONNECTOR · ZERO CREDENTIALS ON CHAMBER",
  },
  {
    anchor: "chamber",
    label: "CENTER · SPRITE-02",
    title: "THE DETONATION CHAMBER",
    body: "bulkhead-chamber is a private Firecracker microVM with zero secrets and a deny-all outbound network policy. Static PDF/ZIP forensics, prompt-injection canaries, and isolated behavioral execution stream here live over SSE.",
    proof: "DENY-ALL EGRESS · ENV SECRETS: 0 · CKPT v1",
  },
  {
    anchor: "scrubber",
    label: "PROOF OF REWIND",
    title: "TIME-TRAVEL SCRUBBER",
    body: "T-0 baseline hash → T+1 dirty filesystem after detonation → T+2 post-rollback hash. When T-0 equals T+2, POST /restore v1 wiped every added or modified file: 0 BYTES PERSISTED.",
    proof: "T-0 === T+2 → 0 BYTES PERSISTED",
  },
  {
    anchor: "verdict",
    label: "RIGHT · EXPLANATION",
    title: "VERDICT, PROOF & DOSSIER",
    body: "Verdict and risk score (0–100) are computed by 100% deterministic Python rules — the model can never downgrade them. Managed OpenRouter only drafts the dossier summary; the finished Markdown report is exported to Box /Bulkhead-Verified with an OPEN IN BOX link. Blocked domains come from Fly's real Egress Audit.",
    proof: "CODE DECIDES · MODEL EXPLAINS",
  },
  {
    anchor: "footer",
    label: "ISOLATION BOUNDARY",
    title: "TWO SPRITES, ONE AIRLOCK",
    body: "Sprite-01 controls Sprite-02 through a scoped token bound to one Sprite; the chamber holds no tokens at all. Press ? for workstation keys or TOUR in the top bar to replay this walkthrough.",
    proof: "SPRITE-01 [ONLINE · IAD] ↔ SPRITE-02 [SEALED]",
  },
];

const CARD_WIDTH = 336;
const MARGIN = 12;
const PAD = 4;

interface Rect {
  left: number;
  top: number;
  width: number;
  height: number;
}

function measure(anchor: string): Rect | null {
  const el = document.querySelector<HTMLElement>(`[data-tour="${anchor}"]`);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  if (r.width < 4 || r.height < 4) return null;
  return { left: r.left, top: r.top, width: r.width, height: r.height };
}

export function SystemTour({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [index, setIndex] = useState(0);
  const [rect, setRect] = useState<Rect | null>(null);
  const step = STEPS[index];

  const recompute = useCallback(() => {
    setRect(measure(step.anchor));
  }, [step.anchor]);

  useEffect(() => {
    if (!open) return;
    recompute();
    window.addEventListener("resize", recompute);
    window.addEventListener("scroll", recompute, true);
    const timer = window.setInterval(recompute, 400);
    return () => {
      window.removeEventListener("resize", recompute);
      window.removeEventListener("scroll", recompute, true);
      window.clearInterval(timer);
    };
  }, [open, recompute]);

  useEffect(() => {
    if (!open) {
      setIndex(0);
      return;
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowRight" || e.key === "Enter") {
        e.preventDefault();
        setIndex((i) => (i + 1) % STEPS.length);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        setIndex((i) => (i - 1 + STEPS.length) % STEPS.length);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const spot: Rect = rect ?? {
    left: MARGIN,
    top: MARGIN,
    width: window.innerWidth - MARGIN * 2,
    height: window.innerHeight - MARGIN * 2,
  };
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const cardWidth = Math.min(CARD_WIDTH, vw - MARGIN * 2);
  const cardHeight = vw < 768 ? 344 : 272;
  const gap = 10;
  const maxLeft = Math.max(MARGIN, vw - cardWidth - MARGIN);
  const maxTop = Math.max(MARGIN, vh - cardHeight - MARGIN);
  const clamp = (n: number, max: number) => Math.max(MARGIN, Math.min(n, max));

  let left = clamp(spot.left, maxLeft);
  let top = clamp(spot.top, maxTop);
  if (spot.left + spot.width + gap + cardWidth <= vw - MARGIN) {
    left = spot.left + spot.width + gap;
    top = clamp(spot.top, maxTop);
  } else if (spot.left - gap - cardWidth >= MARGIN) {
    left = spot.left - gap - cardWidth;
    top = clamp(spot.top, maxTop);
  } else if (spot.top + spot.height + gap + cardHeight <= vh - MARGIN) {
    top = clamp(spot.top + spot.height + gap, maxTop);
    left = clamp(spot.left, maxLeft);
  } else if (spot.top - gap - cardHeight >= MARGIN) {
    top = clamp(spot.top - gap - cardHeight, maxTop);
    left = clamp(spot.left, maxLeft);
  }
  const isLast = index === STEPS.length - 1;

  const dim = "rgba(7, 8, 10, 0.76)";
  const sLeft = Math.max(0, spot.left - PAD);
  const sTop = Math.max(0, spot.top - PAD);
  const sRight = Math.min(vw, spot.left + spot.width + PAD);
  const sBottom = Math.min(vh, spot.top + spot.height + PAD);
  const panels = [
    { left: 0, top: 0, width: vw, height: sTop },
    { left: 0, top: sBottom, width: vw, height: Math.max(0, vh - sBottom) },
    { left: 0, top: sTop, width: sLeft, height: Math.max(0, sBottom - sTop) },
    { left: sRight, top: sTop, width: Math.max(0, vw - sRight), height: Math.max(0, sBottom - sTop) },
  ];

  return createPortal(
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Bulkhead system tour">
      {panels.map((p, i) => (
        <div
          key={i}
          className="fixed"
          onClick={onClose}
          style={{ ...p, background: dim }}
          aria-hidden="true"
        />
      ))}
      <div
        className="fixed pointer-events-none"
        style={{
          left: sLeft,
          top: sTop,
          width: Math.max(0, sRight - sLeft),
          height: Math.max(0, sBottom - sTop),
          border: "1px solid var(--signal-orange)",
        }}
      />
      <div
        className="fixed surface-panel border hairline rounded-[2px] flex flex-col"
        style={{ left, top, width: cardWidth, minHeight: cardHeight }}
      >
        <div className="h-[2px] shrink-0" style={{ background: "var(--signal-orange)" }} />
        <div className="px-4 pt-3 pb-2 flex items-center justify-between border-b hairline">
          <span className="micro-label" style={{ color: "var(--signal-orange)" }}>
            {step.label}
          </span>
          <span className="font-mono-tech text-[10px] font-semibold tabular-nums" style={{ color: "var(--ink-muted)" }}>
            {String(index + 1).padStart(2, "0")} / {String(STEPS.length).padStart(2, "0")}
          </span>
        </div>
        <div className="p-4 flex-1">
          <div className="text-[14px] font-bold tracking-[0.08em] mb-2">{step.title}</div>
          <p className="text-[12px] leading-[1.65]" style={{ color: "var(--ink-secondary)" }}>
            {step.body}
          </p>
          <div
            className="mt-3 px-2 py-1.5 border hairline rounded-[2px] font-mono-tech text-[9px] uppercase tracking-[0.08em] break-all"
            style={{ background: "var(--bg-panel-hover)", color: "var(--ink-primary)" }}
          >
            {step.proof}
          </div>
        </div>
        <div className="px-4 py-2 border-t hairline flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            {STEPS.map((s, i) => (
              <button
                key={s.anchor}
                type="button"
                aria-label={`Step ${i + 1}: ${s.title}`}
                onClick={() => setIndex(i)}
                className="w-2 h-2 border-none cursor-pointer p-0"
                style={{ background: i === index ? "var(--signal-orange)" : "var(--border-seam)" }}
              />
            ))}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="micro-label bg-transparent border-none cursor-pointer hover:opacity-80"
              style={{ color: "var(--ink-muted)" }}
            >
              SKIP
            </button>
            <button
              type="button"
              onClick={() => setIndex((i) => (i - 1 + STEPS.length) % STEPS.length)}
              className="micro-label px-2 py-1 border hairline rounded-[2px] bg-transparent cursor-pointer hover:opacity-80"
            >
              PREV
            </button>
            <button
              type="button"
              onClick={() => (isLast ? onClose() : setIndex((i) => i + 1))}
              className="font-mono-tech text-[10px] font-semibold uppercase tracking-[0.12em] px-2.5 py-1 border-none rounded-[2px] cursor-pointer"
              style={{ background: "var(--signal-orange)", color: "#FFFFFF" }}
            >
              {isLast ? "DONE" : "NEXT"}
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
