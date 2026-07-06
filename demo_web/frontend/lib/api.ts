// Client gọi API demo (được Next proxy sang FastAPI qua /api/*).

import type {
  AppConfig,
  DiagnoseResponse,
  TicketDetail,
  TicketSummary,
} from "./types";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json" },
    cache: "no-store",
    ...init,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body?.detail ?? detail;
    } catch {
      /* giữ statusText */
    }
    throw new Error(`API ${path} → ${res.status}: ${detail}`);
  }
  return res.json() as Promise<T>;
}

// Đọc SSE thủ công (không dùng EventSource vì cần POST body). Server phát các frame
// "event: <name>\ndata: <json>\n\n" — "delta" cho từng mảnh text, "done" cho payload PP4 cuối.
async function diagnoseStream(
  complaint: string,
  onDelta: (text: string) => void,
): Promise<DiagnoseResponse> {
  const res = await fetch("/api/diagnose/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    cache: "no-store",
    body: JSON.stringify({ complaint }),
  });
  if (!res.ok || !res.body) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body?.detail ?? detail;
    } catch {
      /* giữ statusText */
    }
    throw new Error(`API /diagnose/stream → ${res.status}: ${detail}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let done: DiagnoseResponse | null = null;

  while (true) {
    const { value, done: eof } = await reader.read();
    if (eof) break;
    buf += decoder.decode(value, { stream: true });

    let sep;
    while ((sep = buf.indexOf("\n\n")) !== -1) {
      const frame = buf.slice(0, sep);
      buf = buf.slice(sep + 2);
      const eventLine = frame.split("\n").find((l) => l.startsWith("event: "));
      const dataLine = frame.split("\n").find((l) => l.startsWith("data: "));
      if (!eventLine || !dataLine) continue;
      const event = eventLine.slice("event: ".length);
      const data = dataLine.slice("data: ".length);
      if (event === "delta") {
        onDelta(JSON.parse(data) as string);
      } else if (event === "done") {
        done = JSON.parse(data) as DiagnoseResponse;
      } else if (event === "error") {
        throw new Error(JSON.parse(data) as string);
      }
    }
  }
  if (!done) throw new Error("Stream ended without a final result");
  return done;
}

export const api = {
  config: () => req<AppConfig>("/config"),

  diagnose: (complaint: string) =>
    req<DiagnoseResponse>("/diagnose", {
      method: "POST",
      body: JSON.stringify({ complaint }),
    }),

  diagnoseStream,

  escalate: (diagnosisId: string) =>
    req<{ ticket_id: string }>("/tickets", {
      method: "POST",
      body: JSON.stringify({ diagnosis_id: diagnosisId, origin: "escalated" }),
    }),

  tickets: () => req<TicketSummary[]>("/tickets"),

  ticket: (id: string) => req<TicketDetail>(`/tickets/${id}`),

  patchTicket: (id: string, patch: { status?: string; override_rc?: string }) =>
    req<TicketDetail>(`/tickets/${id}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
};
