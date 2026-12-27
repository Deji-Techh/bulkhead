import type { StatusPayload } from "../types";

interface Props {
  status: StatusPayload | null;
  shortcutsOpen: boolean;
  onToggleShortcuts: () => void;
}

export function HardwareFooter({ status, shortcutsOpen, onToggleShortcuts }: Props) {
  return (
    <footer
      data-tour="footer"
      className="h-7 shrink-0 border-t hairline surface-chassis px-4 flex items-center gap-5 font-mono-tech text-[10px] uppercase tracking-[0.08em] overflow-hidden"
      style={{ color: "var(--ink-muted)" }}
    >
      <span className="whitespace-nowrap">
        SPRITE-01: bulkhead-control{" "}
        <span style={{ color: "var(--signal-emerald)" }}>[ONLINE · IAD]</span>
      </span>
      <span className="whitespace-nowrap">
        SPRITE-02: {status?.chamber_sprite ?? "bulkhead-chamber"}{" "}
        <span style={{ color: "var(--signal-orange)" }}>[SEALED]</span>
      </span>
      <span className="hidden xl:flex items-center gap-1.5 whitespace-nowrap">
        <span className="keycap">1</span>
        <span className="keycap">2</span>
        <span className="keycap">3</span>
        <span>FIXTURES</span>
        <span className="keycap">[</span>
        <span className="keycap">]</span>
        <span>SCRUB</span>
      </span>
      <button
        type="button"
        onClick={onToggleShortcuts}
        className="ml-auto flex items-center gap-1.5 whitespace-nowrap bg-transparent border-none cursor-pointer micro-label hover:opacity-80"
        style={{ color: shortcutsOpen ? "var(--signal-orange)" : "var(--ink-muted)" }}
      >
        <span className="keycap">?</span>
        KEYS
      </button>
      <span className="whitespace-nowrap">
        MODE: <span style={{ color: "var(--ink-primary)" }}>{status?.mode ?? "LOCAL"}</span>
      </span>
      <span className="whitespace-nowrap">
        NEUTRALIZED: <span style={{ color: "var(--ink-primary)" }}>{status?.neutralized ?? 0}</span>
      </span>
    </footer>
  );
}
