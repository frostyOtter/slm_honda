"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { AppConfig, TicketDetail, TicketSummary } from "@/lib/types";
import TicketDetailView from "@/components/TicketDetail";
import { Chip, Pill, PriorityDot } from "@/components/ui";

export default function InternalConsole() {
  const [cfg, setCfg] = useState<AppConfig | null>(null);
  const [tickets, setTickets] = useState<TicketSummary[]>([]);
  const [selId, setSelId] = useState<string | null>(null);
  const [detail, setDetail] = useState<TicketDetail | null>(null);

  const refreshList = useCallback(async () => {
    try {
      setTickets(await api.tickets());
    } catch {
      /* giữ danh sách cũ */
    }
  }, []);

  useEffect(() => {
    api.config().then(setCfg).catch(() => setCfg(null));
    refreshList();
    const id = setInterval(refreshList, 5000);
    return () => clearInterval(id);
  }, [refreshList]);

  useEffect(() => {
    if (!selId) {
      setDetail(null);
      return;
    }
    api.ticket(selId).then(setDetail).catch(() => setDetail(null));
  }, [selId]);

  async function patch(p: { status?: string; override_rc?: string }) {
    if (!selId) return;
    await api.patchTicket(selId, p);
    if (p.status === "done") {
      // Resolved tickets drop out of the pending queue — clear the detail pane too.
      setSelId(null);
    } else {
      setDetail(await api.ticket(selId));
    }
    refreshList();
  }

  const nPending = tickets.filter((t) => t.status !== "done").length;

  return (
    <div>
      {/* Header nội bộ */}
      <div className="flex items-center gap-3 rounded-2xl border border-hborder bg-surface2 px-4 py-4 shadow-h">
        <div className="grid h-[42px] w-[42px] shrink-0 place-items-center rounded-xl bg-hred text-[20px] text-white">
          🔒
        </div>
        <div>
          <div className="text-[16px] font-bold tracking-tight text-ink">
            Honda Resolver — Internal
          </div>
          <div className="mt-0.5 text-[12.5px] text-muted">
            Ticket queue (created from the customer chat)
            {cfg ? (
              <>
                {" "}
                · Base{" "}
                <code className="rounded border border-hborder bg-surface px-1.5 py-px">
                  {cfg.base}
                </code>
              </>
            ) : null}
          </div>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-[1.05fr_1.35fr]">
        {/* Hàng đợi */}
        <div>
          <div className="mb-2 flex items-center justify-between gap-2.5">
            <span className="text-[14px] font-bold text-ink">Ticket queue</span>
            <span className="rounded-full border border-hborder bg-surface2 px-2.5 py-0.5 text-[12px] font-semibold text-muted">
              {tickets.length} tickets · {nPending} pending
            </span>
          </div>

          {tickets.length === 0 ? (
            <div className="rounded-2xl border border-hborder bg-surface p-5 text-center text-[13px] text-muted shadow-h">
              No tickets yet. Tickets are created from the customer chat on the left.
            </div>
          ) : (
            <div className="flex flex-col gap-2.5">
              {tickets.map((t) => (
                <QueueCard
                  key={t.ticket_id}
                  t={t}
                  selected={t.ticket_id === selId}
                  onClick={() => setSelId(t.ticket_id)}
                />
              ))}
            </div>
          )}
        </div>

        {/* Chi tiết */}
        <div>
          {detail ? (
            <TicketDetailView t={detail} onPatch={patch} onClose={() => setSelId(null)} />
          ) : (
            <div className="rounded-2xl border border-hborder bg-surface p-6 text-center text-[13px] text-muted shadow-h">
              Select a ticket from the queue to view its details.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function QueueCard({
  t,
  selected,
  onClick,
}: {
  t: TicketSummary;
  selected: boolean;
  onClick: () => void;
}) {
  const when = t.ts.length >= 16 ? `${t.ts.slice(8, 10)}/${t.ts.slice(5, 7)} ${t.ts.slice(11, 16)}` : t.ts;
  const tag = `${t.override_rc || t.root_cause || "?"} · ${t.runbook_id ?? "—"}`;
  return (
    <button
      onClick={onClick}
      className={`rounded-2xl border bg-surface p-3.5 text-left shadow-h transition hover:-translate-y-0.5 hover:border-hred ${
        selected ? "border-hred ring-1 ring-hred" : "border-hborder"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-[13.5px] font-semibold text-ink">
          <PriorityDot difficulty={t.difficulty} />
          {t.customer?.name || "Chat guest"}
        </span>
        <span className="whitespace-nowrap text-[0.78rem] text-faint">{when}</span>
      </div>
      <div className="clamp-2 my-2 rounded-[10px] bg-surface2 px-3 py-2 text-[0.86rem] leading-snug text-ink">
        {t.complaint}
      </div>
      <div className="flex flex-wrap gap-1.5">
        <Pill status={t.status} />
        <Chip>{tag}</Chip>
      </div>
    </button>
  );
}
