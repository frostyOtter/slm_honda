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

export const api = {
  config: () => req<AppConfig>("/config"),

  diagnose: (complaint: string) =>
    req<DiagnoseResponse>("/diagnose", {
      method: "POST",
      body: JSON.stringify({ complaint }),
    }),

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
