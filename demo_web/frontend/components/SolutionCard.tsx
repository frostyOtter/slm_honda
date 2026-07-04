import type { CustomerCard } from "@/lib/types";
import { Stepper } from "./ui";

export default function SolutionCard({ card }: { card: CustomerCard }) {
  return (
    <div className="overflow-hidden rounded-2xl border border-hborder bg-surface shadow-h">
      <div className="border-b border-hborder px-4 py-3">
        <p className="m-0 mb-0.5 text-[12px] text-muted">🔧 Your issue</p>
        <h3 className="m-0 text-[15.5px] font-bold tracking-tight text-ink">{card.rc_label}</h3>
        {card.eta_ttr ? (
          <p className="mt-2 flex items-start gap-1.5 rounded-lg bg-infoSoft px-2.5 py-1.5 text-[11.5px] font-semibold leading-snug text-info">
            <span className="shrink-0">⏱️</span>
            <span>{card.eta_ttr}</span>
          </p>
        ) : null}
      </div>

      <div className="px-4 py-3">
        <p className="m-0 mb-3 text-[13.5px] leading-normal text-ink">{card.why_plain}</p>

        {card.steps.length > 0 ? (
          <>
            <p className="m-0 mb-2.5 text-[13px] font-semibold text-ink">
              ✅ Steps to try:
            </p>
            <div className="flex flex-col gap-2.5">
              {card.steps.map((s, i) => (
                <div key={i} className="flex items-start gap-2.5">
                  <div className="grid h-[22px] w-[22px] shrink-0 place-items-center rounded-full bg-hredSoft text-[12px] font-bold text-hred">
                    {i + 1}
                  </div>
                  <div className="text-[13px] text-ink">
                    <b className="mb-px block">{s.action}</b>
                    {s.expected_time ? (
                      <span className="text-[12px] text-muted">{s.expected_time}</span>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          </>
        ) : null}

        <Stepper
          steps={[
            { label: "Received", done: true },
            { label: "AI analysis", done: true },
            { label: "Awaiting reply", done: false },
            { label: "Resolved", done: false },
          ]}
        />
      </div>
    </div>
  );
}
