import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "./api";
import type {
  FixtureOption,
  FilesystemDiff,
  RunStatus,
  RunSummary,
  SignalBreakdown,
  StatusPayload,
  TelemetryEvent,
} from "./types";
import { TopBar } from "./components/TopBar";
import { PipelineRail } from "./components/PipelineRail";
import { QuarantineQueue } from "./components/QuarantineQueue";
import { DetonationChamber } from "./components/DetonationChamber";
import type { SnapshotMode } from "./components/TimeTravelScrubber";
import type { LogoState } from "./components/BlastApertureLogo";
import { VerdictPanel } from "./components/VerdictPanel";
import { HardwareFooter } from "./components/HardwareFooter";
import { SystemTour } from "./components/SystemTour";

const SCRUB_ORDER: SnapshotMode[] = ["T-0", "T+1", "T+2"];

export default function App() {
  const [status, setStatus] = useState<StatusPayload | null>(null);
  const [coldWake, setColdWake] = useState(false);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [fixtures, setFixtures] = useState<FixtureOption[]>([]);
  const [selectedRun, setSelectedRun] = useState<RunSummary | null>(null);
  const [events, setEvents] = useState<TelemetryEvent[]>([]);
  const [diff, setDiff] = useState<FilesystemDiff | null>(null);
  const [snapshotMode, setSnapshotMode] = useState<SnapshotMode>("T+2");
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);
  const [theme, setTheme] = useState<"ceramic" | "graphite">("ceramic");
  const [mobileTab, setMobileTab] = useState<"queue" | "chamber" | "verdict">("chamber");
  const closeStreamRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    let saved: string | null = null;
    try {
      saved = window.localStorage.getItem("bulkhead:theme");
    } catch {
      saved = null;
    }
    if (saved === "ceramic" || saved === "graphite") setTheme(saved);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      window.localStorage.setItem("bulkhead:theme", theme);
    } catch {
      // private browsing
    }
  }, [theme]);

  const closeTour = useCallback(() => {
    setTourOpen(false);
    try {
      window.localStorage.setItem("bulkhead:tour-seen", "1");
    } catch {
      // private browsing
    }
  }, []);

  useEffect(() => {
    let seen = false;
    try {
      seen = window.localStorage.getItem("bulkhead:tour-seen") === "1";
    } catch {
      seen = true;
    }
    if (seen) return;
    const timer = window.setTimeout(() => setTourOpen(true), 450);
    return () => window.clearTimeout(timer);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [{ status: s }, r] = await Promise.all([api.getStatus(), api.getRuns()]);
      setStatus(s);
      setRuns(r);
      setColdWake(false);
    } catch (err) {
      setColdWake(false);
      setToast(err instanceof Error ? err.message : "control plane unreachable");
    }
  }, []);

  const loadDetail = useCallback(async (id: string) => {
    try {
      const detail = await api.getRunDetail(id);
      setSelectedRun(detail.run);
      setEvents(detail.events);
      setDiff(detail.diff);
    } catch (err) {
      setToast(err instanceof Error ? err.message : "failed to load run");
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      await refresh();
      try {
        const [fixtureList, runList] = await Promise.all([api.getFixtures(), api.getRuns()]);
        if (cancelled) return;
        setFixtures(fixtureList);
        setRuns(runList);
        if (runList.length > 0) void loadDetail(runList[0].id);
      } catch {
        // Fixtures may be unavailable before build step
      }
    })();
    return () => {
      cancelled = true;
      closeStreamRef.current?.();
    };
  }, [refresh, loadDetail]);

  const attachStream = useCallback(
    (run: RunSummary) => {
      closeStreamRef.current?.();
      setSelectedRun(run);
      setEvents([]);
      setDiff(null);
      setSnapshotMode("T+2");
      const ids = new Set<number>();
      closeStreamRef.current = api.streamRun(run.id, {
        onEvent: (ev) => {
          setEvents((prev) => {
            if (ev.id !== undefined) {
              if (ids.has(ev.id)) return prev;
              ids.add(ev.id);
            }
            return [...prev, ev];
          });
        },
        onDone: async () => {
          await refresh();
          await loadDetail(run.id);
          setBusy(false);
        },
        onError: (msg) => setToast(msg),
      });
    },
    [refresh, loadDetail],
  );

  const startRun = useCallback(
    async (promise: Promise<RunSummary>) => {
      setBusy(true);
      setToast(null);
      try {
        const run = await promise;
        setRuns((prev) => [run, ...prev.filter((r) => r.id !== run.id)]);
        attachStream(run);
      } catch (err) {
        setBusy(false);
        setToast(err instanceof Error ? err.message : "trigger failed");
      }
    },
    [attachStream],
  );

  const handleFixture = useCallback(
    (key: string) => void startRun(api.triggerFixture(key)),
    [startRun],
  );

  const handleUpload = useCallback(
    (file: File) => {
      if (file.size > 26214400) {
        setToast("upload exceeds 25 MB limit");
        return;
      }
      void startRun(api.uploadArtifact(file));
    },
    [startRun],
  );

  const handleSyncBox = useCallback(async () => {
    setBusy(true);
    setToast(null);
    try {
      const result = await api.syncBox();
      await refresh();
      if (result.runs.length > 0) {
        const run: RunSummary = result.runs[0];
        setRuns((prev) => [...result.runs, ...prev]);
        attachStream(run);
      } else {
        setToast(result.reason === "local_mode" ? "BOX SYNC AVAILABLE IN SPRITES MODE" : "BOX INBOX EMPTY");
        setBusy(false);
      }
    } catch (err) {
      setBusy(false);
      setToast(err instanceof Error ? err.message : "sync failed");
    }
  }, [refresh, attachStream]);

  const handleSelect = useCallback(
    (id: string) => {
      closeStreamRef.current?.();
      setSelectedRun((prev) => (prev?.id === id ? prev : null));
      void loadDetail(id);
    },
    [loadDetail],
  );

  // Keyboard-first workstation controls
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      if (target && ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      if (tourOpen) {
        if (e.key === "Escape") closeTour();
        return;
      }
      if (e.key.toLowerCase() === "t") {
        setTourOpen(true);
        return;
      }
      if (e.key >= "1" && e.key <= "3") {
        const fixture = fixtures[Number(e.key) - 1];
        if (fixture && !busy) handleFixture(fixture.key);
        return;
      }
      switch (e.key.toLowerCase()) {
        case "s":
          if (!busy) void handleSyncBox();
          break;
        case "[":
        case "]": {
          const dir = e.key === "]" ? 1 : -1;
          setSnapshotMode((cur) => SCRUB_ORDER[(SCRUB_ORDER.indexOf(cur) + dir + SCRUB_ORDER.length) % SCRUB_ORDER.length]);
          break;
        }
        case "arrowup":
        case "arrowdown": {
          if (runs.length === 0) break;
          e.preventDefault();
          const idx = runs.findIndex((r) => r.id === selectedRun?.id);
          const next = (idx + (e.key === "arrowdown" ? 1 : -1) + runs.length) % runs.length;
          handleSelect(runs[next].id);
          break;
        }
        case "?":
          setShortcutsOpen((v) => !v);
          break;
        case "escape":
          setShortcutsOpen(false);
          break;
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [fixtures, busy, handleFixture, handleSyncBox, runs, selectedRun, handleSelect, tourOpen, closeTour]);

  const runStatus: RunStatus | "IDLE" = selectedRun?.status ?? "IDLE";
  const pill =
    runStatus === "IDLE"
      ? `IDLE · ${status?.checkpoint_id ?? "v1"}`
      : runStatus === "ROLLING_BACK"
        ? "REWINDING"
        : runStatus === "COMPLETE"
          ? selectedRun?.verdict === "CLEAN"
            ? "VERIFIED CLEAN"
            : `${selectedRun?.verdict ?? "COMPLETE"} · ${selectedRun?.risk_score ?? 0}/100`
          : "DETONATING";

  const logoState: LogoState =
    runStatus === "ROLLING_BACK"
      ? "rolling_back"
      : ["QUEUED", "SNAPSHOT", "DETONATING", "AUDITING"].includes(runStatus)
        ? "detonating"
        : selectedRun?.verdict === "HOSTILE"
          ? "hostile"
          : "idle";

  const breakdown: SignalBreakdown[] =
    (events.find((ev) => ev.phase === "AUDIT" && ev.layer === "CONTROL" && ev.raw_json?.breakdown)
      ?.raw_json?.breakdown as SignalBreakdown[] | undefined) ?? [];

  return (
    <div className="h-dvh w-screen overflow-hidden flex flex-col surface-chassis">
      <TopBar
        status={pill}
        logoState={logoState}
        fixtures={fixtures}
        busy={busy}
        onFixture={handleFixture}
        onSyncBox={() => void handleSyncBox()}
        onUploadClick={() => document.querySelector<HTMLInputElement>('input[type="file"]')?.click()}
        onOpenTour={() => setTourOpen(true)}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "ceramic" ? "graphite" : "ceramic"))}
      />

      {coldWake && (
        <div
          className="fixed top-12 left-0 right-0 z-20 h-5 flex items-center px-4 font-mono-tech text-[10px] uppercase tracking-[0.14em]"
          style={{ background: "var(--signal-orange)", color: "#FFFFFF" }}
        >
          WAKING SPRITE-01 (IAD)...
        </div>
      )}

      <PipelineRail status={runStatus} events={events} />

      <div className="h-10 shrink-0 border-b hairline surface-chassis flex items-stretch md:hidden">
        {(["queue", "chamber", "verdict"] as const).map((tab) => (
          <button
            key={tab}
            type="button"
            onClick={() => setMobileTab(tab)}
            className="flex-1 relative bg-transparent border-none cursor-pointer micro-label"
            style={{ color: mobileTab === tab ? "var(--signal-orange)" : "var(--ink-muted)" }}
          >
            {tab === "queue" ? `QUEUE · ${runs.length}` : tab === "chamber" ? "CHAMBER" : "VERDICT"}
            {mobileTab === tab && (
              <span
                className="absolute bottom-0 left-0 right-0 h-[2px]"
                style={{ background: "var(--signal-orange)" }}
              />
            )}
          </button>
        ))}
      </div>

      <main className="flex min-h-0 flex-1 h-[calc(100dvh-152px)] md:h-[calc(100dvh-112px)]">
        <div
          className={`${mobileTab === "queue" ? "flex" : "hidden"} md:flex min-w-0 flex-1 md:flex-none`}
        >
          <QuarantineQueue
            runs={runs}
            selectedId={selectedRun?.id ?? null}
            onSelect={(id) => {
              handleSelect(id);
              setMobileTab("verdict");
            }}
            onUpload={handleUpload}
            onSyncBox={() => void handleSyncBox()}
            busy={busy}
          />
        </div>
        <div
          className={`${mobileTab === "chamber" ? "flex" : "hidden"} md:flex min-w-0 flex-1`}
        >
          <DetonationChamber
            events={events}
            diff={diff}
            snapshotMode={snapshotMode}
            onSnapshotMode={setSnapshotMode}
            checkpointId={status?.checkpoint_id ?? "v1"}
            modeLabel={status?.mode ?? "LOCAL"}
          />
        </div>
        <div
          className={`${mobileTab === "verdict" ? "flex" : "hidden"} md:flex min-w-0 flex-1 md:flex-none`}
        >
          <VerdictPanel
            run={selectedRun}
            diff={diff}
            breakdown={breakdown}
            checkpointId={status?.checkpoint_id ?? "v1"}
            mode={status?.mode ?? "LOCAL"}
          />
        </div>
      </main>

      <HardwareFooter
        status={status}
        shortcutsOpen={shortcutsOpen}
        onToggleShortcuts={() => setShortcutsOpen((v) => !v)}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "ceramic" ? "graphite" : "ceramic"))}
      />

      {shortcutsOpen && (
        <div
          className="fixed bottom-9 left-4 z-30 w-[300px] surface-panel border hairline rounded-[2px]"
          role="dialog"
          aria-label="Keyboard shortcuts"
        >
          <div className="px-3 py-2 border-b hairline section-label">WORKSTATION KEYS</div>
          {[
            ["1 2 3", "Trigger demo payloads"],
            ["↑ ↓", "Select run in queue"],
            ["[ ]", "Scrub T-0 / T+1 / T+2"],
            ["S", "Sync Box inbox"],
            ["T", "Replay system tour"],
            ["?", "Toggle this legend"],
            ["ESC", "Close overlays"],
          ].map(([keys, label]) => (
            <div key={keys} className="px-3 py-1.5 border-b hairline last:border-b-0 flex items-center justify-between">
              <span className="font-mono-tech text-[10px] flex gap-1">
                {keys.split(" ").map((k) => <span key={k} className="keycap">{k}</span>)}
              </span>
              <span className="micro-label" style={{ color: "var(--ink-secondary)" }}>{label}</span>
            </div>
          ))}
        </div>
      )}

      <SystemTour open={tourOpen} onClose={closeTour} />

      {toast && (
        <div
          className="fixed bottom-9 right-4 z-30 px-3 py-2 border hairline rounded-[2px] surface-panel font-mono-tech text-[10px] flex items-center gap-3"
          style={{ color: "var(--signal-orange)" }}
        >
          <span>{toast}</span>
          <button
            type="button"
            onClick={() => setToast(null)}
            className="bg-transparent border-none cursor-pointer micro-label"
          >
            DISMISS
          </button>
        </div>
      )}
    </div>
  );
}
