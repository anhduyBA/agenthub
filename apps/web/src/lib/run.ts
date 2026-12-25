import { ApiError, authFetch } from "./api";
import type { Run, RunState } from "./types";

const ACTIVE: ReadonlySet<RunState> = new Set(["created", "offered", "accepted", "running"]);
export const isActive = (state: RunState): boolean => ACTIVE.has(state);

export type StreamEvent = { id: string; event: string; data: string };

/** Tách sự kiện SSE từ các mẩu text; một sự kiện có thể bị cắt ở bất kỳ đâu. */
export function sseParser(onEvent: (event: StreamEvent) => void): (chunk: string) => void {
  let buffer = "";
  let id = "";
  let event = "message";
  let data: string[] = [];
  return (chunk) => {
    buffer += chunk;
    const lines = buffer.split("\n");
    buffer = lines.pop()!;
    for (const raw of lines) {
      const line = raw.endsWith("\r") ? raw.slice(0, -1) : raw;
      if (line === "") {
        if (data.length) onEvent({ id, event, data: data.join("\n") });
        event = "message";
        data = [];
        continue;
      }
      const colon = line.indexOf(":");
      if (colon === 0) continue; // ": keepalive"
      const field = colon < 0 ? line : line.slice(0, colon);
      const value = colon < 0 ? "" : line.slice(colon + 1).replace(/^ /, "");
      if (field === "data") data.push(value);
      else if (field === "id") id = value;
      else if (field === "event") event = value;
    }
  };
}

const wait = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    function done() {
      clearTimeout(timer);
      signal.removeEventListener("abort", done);
      resolve();
    }
    const timer = setTimeout(done, ms);
    signal.addEventListener("abort", done, { once: true });
  });

/**
 * Theo dõi run tới khi kết thúc. Dùng fetch vì EventSource không gửi được header
 * Authorization. Đứt mạng thì nối lại từ sự kiện cuối bằng Last-Event-ID.
 */
export async function watchRun(
  runId: string,
  onRun: (run: Run) => void,
  onConnected: (connected: boolean) => void,
  signal: AbortSignal,
  retryMs = 3000,
): Promise<void> {
  let lastId = "";
  let finished = false;
  while (!signal.aborted) {
    try {
      const response = await authFetch(`/v1/runs/${encodeURIComponent(runId)}/events`, {
        headers: { Accept: "text/event-stream", ...(lastId && { "Last-Event-ID": lastId }) },
        signal,
      });
      if (signal.aborted) {
        await response.body?.cancel();
        return;
      }
      onConnected(true);
      const feed = sseParser((message) => {
        if (finished || signal.aborted || message.event !== "run") return;
        if (lastId && message.id && Number(message.id) <= Number(lastId)) return;
        const run = JSON.parse(message.data) as Run;
        if (message.id) lastId = message.id;
        finished = !isActive(run.state);
        onRun(run);
      });
      const reader = response.body!.pipeThrough(new TextDecoderStream(), { signal }).getReader();
      try {
        while (!finished && !signal.aborted) {
          const { done, value } = await reader.read();
          if (done) break;
          feed(value);
        }
      } finally {
        await reader.cancel();
      }
    } catch (error) {
      if (signal.aborted) return;
      // 4xx thì gửi lại cũng vậy: để màn hình báo lỗi.
      if (error instanceof ApiError && error.status < 500) throw error;
    }
    if (finished || signal.aborted) return;
    onConnected(false);
    await wait(retryMs, signal);
  }
}
