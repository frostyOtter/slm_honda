"use client";

import { useState } from "react";
import type { TicketDetail } from "@/lib/types";
import { ConfidenceBar, likelihoodPct } from "./ui";

const RC_LABEL: Record<string, string> = {
  TCU_OFFLINE: "Vehicle offline (TCU offline)",
  ENTITLEMENT_CACHE_STALE: "App showing stale data (cache stale)",
  ELIGIBILITY_RULE_CONFLICT: "Entitlement rule conflict",
  INSUFFICIENT_EVIDENCE: "Insufficient evidence (abstain)",
};

const RC_OPTIONS = Object.keys(RC_LABEL);

export default function TicketDetailView({
  t,
  onPatch,
}: {
  t: TicketDetail;
  onPatch: (patch: { status?: string; override_rc?: string }) => void;
}) {
  const effRc = t.override_rc || t.root_cause || "?";
  const [ovr, setOvr] = useState(RC_OPTIONS[0]);
  const conf = t.confidence;

  const diff = t.differential || [];

  return (
    <div className="overflow-hidden rounded-2xl border border-hborder bg-surface shadow-h">
      {/* Header */}
      <div className="border-b border-hborder p-4">
        <div className="font-mono text-[11.5px] text-faint">
          {t.ticket_id} · {t.ts?.slice(0, 16).replace("T", " ")}
        </div>
        <h2 className="my-1 text-[18px] font-bold tracking-tight text-ink">
          {RC_LABEL[effRc] ?? effRc}
        </h2>
        <div className="flex flex-wrap gap-1.5">
          <Chip>
            Runbook <b className="text-ink">{t.runbook_id ?? "—"}</b>
          </Chip>
          <Chip>
            Difficulty <b className="text-ink">{t.difficulty ?? "—"}</b>
          </Chip>
          {conf != null ? (
            <Chip>
              Confidence <b className="text-ink">{conf}</b>
            </Chip>
          ) : null}
          {t.override_rc ? (
            <Chip>
              ✏️ Override <b className="text-ink">{t.override_rc}</b>
            </Chip>
          ) : null}
        </div>
      </div>

      {/* Body */}
      <div className="flex flex-col gap-4 p-4">
        <Section title="Customer complaint">
          <div className="rounded-r-lg border-l-[3px] border-hred bg-surface2 px-3.5 py-3 text-[13px] leading-normal text-ink">
            {t.complaint || "—"}
          </div>
        </Section>

        {diff.length > 0 ? (
          <Section title="Differential diagnosis">
            <div className="flex flex-col gap-3">
              {diff.map((d, i) => (
                <ConfidenceBar
                  key={i}
                  label={d.rc}
                  why={d.why}
                  lead={i === 0}
                  pct={
                    i === 0 && conf != null
                      ? Math.max(3, Math.min(100, Math.round(conf * 100)))
                      : likelihoodPct(d.likelihood)
                  }
                />
              ))}
            </div>
          </Section>
        ) : null}

        {t.evidence_in_ticket?.length ? (
          <Section title="Evidence in ticket (cue-grounded)">
            <div className="flex flex-col gap-1.5">
              {t.evidence_in_ticket.map((e, i) => (
                <div
                  key={i}
                  className="rounded-lg border border-hborder bg-surface2 px-2.5 py-1.5 text-[12.5px] text-ink"
                >
                  “{e}”
                </div>
              ))}
            </div>
          </Section>
        ) : null}

        <div className="flex items-center gap-2.5 rounded-[10px] bg-okSoft px-3 py-2.5 text-[12.5px] leading-snug text-ok">
          🛡️ Diagnosis is grounded only in cues from the ticket — no invented telemetry (timestamps,
          “record found”, …).
        </div>

        {t.owner_team ? (
          <Section title={`Owner team: ${t.owner_team}`}>
            <div className="flex flex-col gap-1">
              {(t.to_confirm?.length ? t.to_confirm : ["—"]).map((c, i) => (
                <div key={i} className="text-[13px] text-ink">
                  ☐ {c}
                </div>
              ))}
            </div>
          </Section>
        ) : null}

        {t.customer_email ? (
          <Section title="Customer email">
            <pre className="max-h-52 overflow-auto whitespace-pre-wrap rounded-lg border border-hborder bg-surface2 p-3 text-[12px] leading-normal text-ink">
              {t.customer_email}
            </pre>
          </Section>
        ) : null}
      </div>

      {/* Actions */}
      <div className="flex flex-wrap items-center gap-2.5 border-t border-hborder p-4">
        <button
          onClick={() => onPatch({ status: "done" })}
          disabled={t.status === "done"}
          className="flex-1 rounded-[11px] bg-hred px-3 py-2.5 text-[13px] font-semibold text-white transition hover:bg-hredStrong disabled:opacity-50"
        >
          ✔️ Mark resolved
        </button>
        <div className="flex flex-1 items-center gap-2">
          <select
            value={ovr}
            onChange={(e) => setOvr(e.target.value)}
            className="min-w-0 flex-1 rounded-[11px] border border-hborder bg-surface2 px-3 py-2.5 text-[13px] text-ink outline-none"
          >
            {RC_OPTIONS.map((rc) => (
              <option key={rc} value={rc}>
                {rc}
              </option>
            ))}
          </select>
          <button
            onClick={() => onPatch({ override_rc: ovr })}
            className="rounded-[11px] border border-hborder bg-surface2 px-3 py-2.5 text-[13px] font-semibold text-ink transition hover:border-hborderStrong"
          >
            ✏️ Override RC
          </button>
        </div>
      </div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <h4 className="m-0 mb-2 text-[11px] font-bold uppercase tracking-wider text-faint">
        {title}
      </h4>
      {children}
    </div>
  );
}

function Chip({ children }: { children: React.ReactNode }) {
  return (
    <span className="rounded-lg border border-hborder bg-surface2 px-2.5 py-1 text-[11.5px] text-muted">
      {children}
    </span>
  );
}
