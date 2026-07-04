// Primitive UI dùng chung (bám design system Honda).

export function Pill({ status }: { status: string }) {
  const done = status === "done";
  const cls = done ? "bg-okSoft text-ok" : "bg-warnSoft text-warn";
  const label = done ? "🟢 Resolved" : "🟡 Pending";
  return (
    <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${cls}`}>
      {label}
    </span>
  );
}

export function Chip({ children }: { children: React.ReactNode }) {
  return (
    <span className="rounded-full border border-hborder bg-surface2 px-2.5 py-0.5 text-[11.5px] text-muted">
      {children}
    </span>
  );
}

export function PriorityDot({ difficulty }: { difficulty: string | null }) {
  const tone =
    difficulty === "hard"
      ? "bg-hred"
      : difficulty === "abstain"
        ? "bg-faint"
        : "bg-warn";
  return <span className={`inline-block h-[9px] w-[9px] shrink-0 rounded-full ${tone}`} />;
}

// Đổi likelihood (số 0–1/0–100 hoặc nhãn high/medium/low) → % rộng thanh confidence.
export function likelihoodPct(v: string | number): number {
  if (typeof v === "number") {
    const pct = v <= 1 ? v * 100 : v;
    return Math.max(3, Math.min(100, Math.round(pct)));
  }
  const map: Record<string, number> = {
    high: 85,
    "very high": 92,
    medium: 50,
    med: 50,
    moderate: 50,
    low: 20,
    "very low": 10,
  };
  return map[String(v).trim().toLowerCase()] ?? 40;
}

export function ConfidenceBar({
  label,
  why,
  pct,
  lead = false,
}: {
  label: string;
  why?: string;
  pct: number;
  lead?: boolean;
}) {
  return (
    <div className="grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1.5">
      <div className={`flex flex-col text-[12.5px] text-ink ${lead ? "font-bold" : ""}`}>
        <span>{label}</span>
        {why ? <span className="mt-px text-[11.5px] font-normal text-muted">{why}</span> : null}
      </div>
      <span className="text-right text-[12px] tabular-nums text-muted">{pct}%</span>
      <div className="col-span-2 h-[7px] overflow-hidden rounded-md bg-surface2">
        <div
          className={`h-full rounded-md ${lead ? "bg-hred" : "bg-hborderStrong"}`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export function Stepper({ steps }: { steps: { label: string; done: boolean }[] }) {
  return (
    <div className="mt-4 flex items-start">
      {steps.map((s, i) => {
        const last = i === steps.length - 1;
        return (
          <div
            key={i}
            className={`relative flex-1 text-center text-[11px] ${
              s.done ? "font-semibold text-ink" : "text-faint"
            }`}
          >
            <span
              className={`mx-auto mb-1.5 block h-[15px] w-[15px] rounded-full border-2 ${
                s.done ? "border-hred bg-hred" : "border-hborderStrong bg-surface2"
              }`}
            />
            {s.label}
            {!last ? (
              <span
                className={`absolute top-[6px] left-[62%] right-[-38%] h-[2px] ${
                  s.done ? "bg-hred" : "bg-hborderStrong"
                }`}
              />
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
