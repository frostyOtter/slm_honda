"use client";

import type { CustomerCard } from "@/lib/types";
import { useTypewriter, Cursor } from "@/lib/typewriter";

// Card đến từ SSE `done` (JSON đầy đủ) nên không stream được theo ký tự qua network như
// customer_email — gõ lại hiệu ứng đó ở client: nhả why_plain rồi từng step, TỪNG KÝ TỰ một,
// theo thứ tự, thay vì hiện nguyên khối. Không đổi latency đo được (model.generate), chỉ là
// hiệu ứng UI phía sau khi payload đã có đủ.
export default function SolutionCard({ card }: { card: CustomerCard }) {
  const segments = [card.why_plain, ...card.steps.map((s) => s.action)];
  const { shownLens, activeIdx } = useTypewriter(segments, card);

  const whyShown = card.why_plain.slice(0, shownLens[0]);

  return (
    <div className="overflow-hidden rounded-2xl border border-hborder bg-surface shadow-h">
      <div className="border-b border-hborder px-4 py-3">
        <p className="m-0 mb-0.5 text-[12px] text-muted">Your issue</p>
        <h3 className="m-0 text-[15.5px] font-bold tracking-tight text-ink">{card.rc_label}</h3>
        {card.eta_ttr ? (
          <p className="mt-2 rounded-lg bg-infoSoft px-2.5 py-1.5 text-[11.5px] font-semibold leading-snug text-info">
            {card.eta_ttr}
          </p>
        ) : null}
      </div>

      <div className="px-4 py-3">
        <p className="m-0 mb-3 text-[13.5px] leading-normal text-ink">
          {whyShown}
          {activeIdx === 0 ? <Cursor /> : null}
        </p>

        {card.steps.length > 0 && shownLens[0] === card.why_plain.length ? (
          <>
            <p className="m-0 mb-2.5 text-[13px] font-semibold text-ink">Steps to try:</p>
            <div className="flex flex-col gap-2.5">
              {card.steps.map((s, i) => {
                const len = shownLens[i + 1];
                if (len <= 0) return null;
                const done = len === s.action.length;
                return (
                  <div key={i} className="flex items-start gap-2.5">
                    <div className="grid h-[22px] w-[22px] shrink-0 place-items-center rounded-full bg-hredSoft text-[12px] font-bold text-hred">
                      {i + 1}
                    </div>
                    <div className="text-[13px] text-ink">
                      <b className="mb-px block">
                        {s.action.slice(0, len)}
                        {activeIdx === i + 1 ? <Cursor /> : null}
                      </b>
                      {done && s.expected_time ? (
                        <span className="text-[12px] text-muted">{s.expected_time}</span>
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </div>
          </>
        ) : null}
      </div>
    </div>
  );
}
