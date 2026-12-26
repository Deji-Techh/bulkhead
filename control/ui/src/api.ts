import type { FixtureOption, RunDetail, RunSummary, StatusPayload, TelemetryEvent } from "./types";

const WAKE_DELAYS_MS = [500, 1000, 2000];

async function sleep(ms: number): Promise<void> {
  await new Promise((resolve) => setTimeout(resolve, ms));
}

async function request<T>(path: string, init?: RequestInit): Promise<{ data: T; coldWake: boolean }> {
  let coldWake = false;
  for (let attempt = 0; attempt <= WAKE_DELAYS_MS.length; attempt++) {
    const started = performance.now();
    try {
      const resp = await fetch(path, init);
      if (resp.status === 502 || resp.status === 503) {
        throw new Error(`waking sprite (${resp.status})`);
      }
      if (!resp.ok) {
        const text = await resp.text();
        throw new Error(`${resp.status}: ${text}`);
      }
      if (performance.now() - started > 500) coldWake = true;
      return { data: (await resp.json()) as T, coldWake };
    } catch (err) {
      const transient =
        err instanceof TypeError ||
        (err instanceof Error && err.message.startsWith("waking sprite"));
      if (!transient || attempt === WAKE_DELAYS_MS.length) throw err;
      coldWake = true;
      await sleep(WAKE_DELAYS_MS[attempt]);
    }
  }
  throw new Error("unreachable");
}

export async function getStatus(): Promise<{ status: StatusPayload; coldWake: boolean }> {
  const { data, coldWake } = await request<StatusPayload>("/api/status");
  return { status: data, coldWake };
}

export async function getRuns(): Promise<RunSummary[]> {
  const { data } = await request<RunSummary[]>("/api/runs");
  return data;
}

export async function getRunDetail(id: string): Promise<RunDetail> {
  const { data } = await request<RunDetail>(`/api/runs/${encodeURIComponent(id)}`);
  return data;
}

export async function getFixtures(): Promise<FixtureOption[]> {
  const { data } = await request<FixtureOption[]>("/api/fixtures");
  return data;
}

export async function triggerFixture(key: string): Promise<RunSummary> {
  const { data } = await request<RunSummary>(`/api/demo/${encodeURIComponent(key)}`, {
    method: "POST",
  });
  return data;
}

export async function uploadArtifact(file: File): Promise<RunSummary> {
  const body = new FormData();
  body.append("file", file);
  const { data } = await request<RunSummary>("/api/upload", { method: "POST", body });
  return data;
}

export async function syncBox(): Promise<{ synced: number; runs: RunSummary[]; reason?: string }> {
  const { data } = await request<{ synced: number; runs: RunSummary[]; reason?: string }>("/api/sync-box", {
    method: "POST",
  });
  return data;
}

export interface StreamHandlers {
  onEvent: (event: TelemetryEvent) => void;
  onDone: (run: RunSummary | null) => void;
  onError?: (message: string) => void;
}

export function streamRun(runId: string, handlers: StreamHandlers): () => void {
  const source = new EventSource(`/api/runs/${encodeURIComponent(runId)}/stream`);
  source.onmessage = (msg) => {
    try {
      const payload = JSON.parse(msg.data) as { type: string; data: unknown };
      if (payload.type === "event") {
        handlers.onEvent(payload.data as TelemetryEvent);
      } else if (payload.type === "done") {
        handlers.onDone(payload.data as RunSummary | null);
        source.close();
      }
    } catch {
      // Ignore malformed frames
    }
  };
  source.onerror = () => {
    handlers.onError?.("SSE connection interrupted");
  };
  return () => source.close();
}
