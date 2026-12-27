import type { StatusPayload } from "../types";

interface Props {
  status: StatusPayload | null;
  shortcutsOpen: boolean;
  onToggleShortcuts: () => void;
  theme: "ceramic" | "graphite";
  onToggleTheme: () => void;
}

export function HardwareFooter({ status, shortcutsOpen, onToggleShortcuts, theme, onToggleTheme }: Props) {
  return (
    <footer
      data-tour="footer"
      className="h-7 shrink-0 border-t hairline surface-chassis px-2.5 md:px-4 flex items-center gap-2 md:gap-5 font-mono-tech text-[10px] md:text-[11px] uppercase tracking-[0.05em] md:tracking-[0.06em] overflow-hidden"
      style={{ color: "var(--ink-muted)" }}
    >
      <button
        type="button"
        onClick={onToggleTheme}
        className="micro-label px-1.5 py-0.5 border hairline rounded-[2px] bg-transparent cursor-pointer md:hidden"
        style={{ color: "var(--signal-orange)" }}
      >
        {theme === "ceramic" ? "CERAMIC" : "GRAPHITE"}
      </button>
      <span className="whitespace-nowrap hidden md:inline">
        SPRITE-01: bulkhead-control{" "}
        <span style={{ color: "var(--signal-emerald)" }}>[ONLINE · IAD]</span>
      </span>
      <span className="whitespace-nowrap">
        <span className="hidden md:inline">SPRITE-02: </span>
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
        className="ml-auto hidden md:flex items-center gap-1.5 whitespace-nowrap bg-transparent border-none cursor-pointer micro-label hover:opacity-80"
        style={{ color: shortcutsOpen ? "var(--signal-orange)" : "var(--ink-muted)" }}
      >
        <span className="keycap">?</span>
        KEYS
      </button>
      <span className="whitespace-nowrap hidden md:inline">
        MODE: <span style={{ color: "var(--ink-primary)" }}>{status?.mode ?? "LOCAL"}</span>
      </span>
      <span className="whitespace-nowrap hidden md:inline">
        NEUTRALIZED: <span style={{ color: "var(--ink-primary)" }}>{status?.neutralized ?? 0}</span>
      </span>
      <span className="whitespace-nowrap md:hidden">
        MODE: <span style={{ color: "var(--ink-primary)" }}>{status?.mode ?? "LOCAL"}</span>
      </span>
    </footer>
  );
}
