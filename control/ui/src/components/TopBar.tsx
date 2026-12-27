import { useEffect, useRef, useState, type CSSProperties } from "react";
import { BlastApertureLogo, type LogoState } from "./BlastApertureLogo";
import type { FixtureOption, Verdict } from "../types";

interface TopBarProps {
  status: string;
  logoState: LogoState;
  fixtures: FixtureOption[];
  busy: boolean;
  onFixture: (key: string) => void;
  onSyncBox: () => void;
  onUploadClick: () => void;
  onOpenTour: () => void;
  theme: "ceramic" | "graphite";
  onToggleTheme: () => void;
}

const STATUS_STYLE: Record<string, CSSProperties> = {
  IDLE: { color: "var(--ink-secondary)", background: "var(--bg-panel-hover)" },
  VERIFIED_CLEAN: { color: "var(--signal-emerald)", background: "var(--signal-emerald-dim)" },
  DETONATING: { color: "var(--signal-orange)", background: "var(--signal-orange-dim)" },
  ROLLING_BACK: { color: "var(--signal-amber)", background: "var(--signal-amber-dim)" },
  SUSPICIOUS: { color: "var(--signal-amber)", background: "var(--signal-amber-dim)" },
};

const EXPECTED_COLOR: Record<string, string> = {
  HOSTILE: "var(--signal-orange)",
  SUSPICIOUS: "var(--signal-amber)",
  CLEAN: "var(--signal-emerald)",
};

function statusStyle(status: string): CSSProperties {
  if (STATUS_STYLE[status]) return STATUS_STYLE[status];
  if (status.startsWith("SUSPICIOUS")) return STATUS_STYLE.SUSPICIOUS;
  if (status.startsWith("HOSTILE")) return STATUS_STYLE.DETONATING;
  return STATUS_STYLE.DETONATING;
}

export function TopBar({
  status,
  logoState,
  fixtures,
  busy,
  onFixture,
  onSyncBox,
  onUploadClick,
  onOpenTour,
  theme,
  onToggleTheme,
}: TopBarProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const onDown = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenuOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [menuOpen]);

  const style = statusStyle(status);

  return (
    <header
      data-tour="topbar"
      className="h-12 shrink-0 border-b hairline surface-chassis flex items-center justify-between px-2.5 md:px-4 gap-2 md:gap-4"
    >
      <div className="flex items-center gap-2 md:gap-3 min-w-0">
        <BlastApertureLogo state={logoState} size={24} />
        <span className="text-[14px] md:text-[15px] font-bold tracking-[0.12em] md:tracking-[0.16em]">BULKHEAD</span>
        <span className="micro-label border-l hairline pl-3 hidden md:inline">UNIT BH-01</span>
      </div>

      <div
        className="font-mono-tech text-[10px] md:text-[11px] uppercase tracking-[0.08em] md:tracking-[0.1em] px-2 md:px-2.5 py-1.5 rounded-[2px] border hairline whitespace-nowrap flex items-center gap-2 min-w-0 max-w-[104px] md:max-w-none overflow-hidden"
        style={style}
        role="status"
        aria-live="polite"
      >
        <span className="led" style={{ background: style.color }} />
        <span className="hidden md:inline">{status}</span>
        <span className="md:hidden">{status.split(" · ")[0]}</span>
      </div>

      <div className="flex items-center gap-1.5 md:gap-2 shrink-0">
        <button
          type="button"
          onClick={onToggleTheme}
          aria-label="Toggle chassis theme"
          className="micro-label px-2.5 py-1.5 border hairline rounded-[2px] surface-panel hover:bg-[var(--bg-panel-hover)] cursor-pointer transition-colors duration-150 hidden md:inline-block"
        >
          {theme === "ceramic" ? "CERAMIC" : "GRAPHITE"}
        </button>

        <button
          type="button"
          onClick={onOpenTour}
          className="micro-label px-2 md:px-2.5 py-1.5 border hairline rounded-[2px] surface-panel hover:bg-[var(--bg-panel-hover)] cursor-pointer transition-colors duration-150"
          style={{ color: "var(--signal-orange)" }}
        >
          TOUR
        </button>

        <button
          type="button"
          onClick={onUploadClick}
          disabled={busy}
          className="micro-label px-3 py-1.5 border hairline rounded-[2px] surface-panel hover:bg-[var(--bg-panel-hover)] disabled:opacity-40 cursor-pointer transition-colors duration-150 hidden md:inline-block"
        >
          UPLOAD
        </button>

        <button
          type="button"
          onClick={onSyncBox}
          disabled={busy}
          className="micro-label px-3 py-1.5 border hairline rounded-[2px] surface-panel hover:bg-[var(--bg-panel-hover)] disabled:opacity-40 cursor-pointer transition-colors duration-150 hidden md:inline-block"
        >
          SYNC BOX
        </button>

        <div ref={menuRef} className="relative flex rounded-[2px] overflow-visible border" style={{ borderColor: "var(--signal-orange)" }}>
          <button
            type="button"
            onClick={() => fixtures[0] && onFixture(fixtures[0].key)}
            disabled={busy || fixtures.length === 0}
            className="font-mono-tech text-[11px] font-semibold uppercase tracking-[0.1em] px-3 py-1.5 border-none cursor-pointer disabled:opacity-50"
            style={{ background: "var(--signal-orange)", color: "#FFFFFF" }}
          >
            <span className="hidden md:inline">RUN DEMO PAYLOAD</span>
            <span className="md:hidden">DEMO</span>
          </button>
          <button
            type="button"
            aria-label="Choose demo payload"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((v) => !v)}
            disabled={busy || fixtures.length === 0}
            className="w-6 flex items-center justify-center border-l cursor-pointer disabled:opacity-50"
            style={{
              background: "var(--signal-orange)",
              color: "#FFFFFF",
              borderColor: "rgba(255,255,255,0.35)",
            }}
          >
            <span
              className="font-mono-tech text-[10px] transition-transform duration-150"
              style={{ transform: menuOpen ? "rotate(180deg)" : "none", transitionTimingFunction: "var(--ease-mech)" }}
            >
              ▾
            </span>
          </button>

          {menuOpen && (
            <div
              className="absolute right-0 top-full mt-[3px] w-[272px] z-40 surface-panel border hairline rounded-[2px]"
              style={{ transition: "opacity 180ms var(--ease-mech)" }}
              role="menu"
            >
              <div className="px-3 py-2 border-b hairline micro-label">SELECT ADVERSARIAL FIXTURE</div>
              {fixtures.map((f, idx) => (
                <button
                  key={f.key}
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenuOpen(false);
                    onFixture(f.key);
                  }}
                  className="w-full flex items-center gap-2.5 px-3 py-2.5 border-b hairline last:border-b-0 bg-transparent border-x-0 border-t-0 text-left cursor-pointer hover:bg-[var(--bg-panel-hover)] transition-colors duration-150"
                >
                  <span className="keycap">{idx + 1}</span>
                  <div className="min-w-0 flex-1">
                    <div className="text-[11px] font-medium truncate">{f.label}</div>
                    <div className="font-mono-tech text-[9px] truncate" style={{ color: "var(--ink-muted)" }}>
                      {f.filename}
                    </div>
                  </div>
                  <span
                    className="font-mono-tech text-[9px] font-semibold tracking-[0.08em]"
                    style={{ color: EXPECTED_COLOR[f.expected as Verdict] ?? "var(--ink-muted)" }}
                  >
                    {f.expected}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
