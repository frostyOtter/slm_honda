"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import type { CustomerCard } from "@/lib/types";
import SolutionCard from "@/components/SolutionCard";

// Công cụ chẩn đoán một lượt (không phải chatbot): khách mô tả sự cố → ra thẳng SolutionCard
// (hoặc thông báo tạo ticket / xin thêm thông tin). Không transcript, không bong bóng, không avatar.
type Result =
  | { kind: "card"; card: CustomerCard; diagnosisId: string }
  | { kind: "handoff"; ticketId: string; message?: string }
  | { kind: "text"; text: string };

const PLACEHOLDER =
  "e.g. I bought Remote Start 3 days ago and it still won't work. The subscription shows active though.";

export default function CustomerConsole() {
  const [input, setInput] = useState("");
  const [asked, setAsked] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);

  async function submit() {
    const text = input.trim();
    if (!text || busy) return;
    setAsked(text);
    setBusy(true);
    setResult(null);
    try {
      const r = await api.diagnose(text);
      if (r.outcome === "card" && r.card) {
        setResult({ kind: "card", card: r.card, diagnosisId: r.diagnosis_id ?? "" });
      } else if (r.ticket_id) {
        setResult({ kind: "handoff", ticketId: r.ticket_id, message: r.message ?? undefined });
      } else {
        setResult({ kind: "text", text: r.message ?? "No resolution available." });
      }
    } catch (e) {
      setResult({ kind: "text", text: `Connection error: ${(e as Error).message}` });
    } finally {
      setBusy(false);
    }
  }

  function reset() {
    setInput("");
    setAsked(null);
    setResult(null);
  }

  function resolveOk() {
    setResult({ kind: "text", text: "Great — glad the issue is sorted." });
  }

  async function escalate() {
    if (result?.kind !== "card") return;
    const id = result.diagnosisId;
    if (!id) return;
    setBusy(true);
    try {
      const r = await api.escalate(id);
      setResult({ kind: "handoff", ticketId: r.ticket_id });
    } catch (e) {
      setResult({ kind: "text", text: `Error: ${(e as Error).message}` });
    } finally {
      setBusy(false);
    }
  }

  const showForm = !result && !busy;

  return (
    <div className="mx-auto max-w-[560px]">
      {/* Header trung tính — không nhân vật bot, không trạng thái Online */}
      <div className="rounded-2xl border border-hborder bg-surface px-4 py-3.5 shadow-h">
        <h2 className="m-0 text-[15px] font-bold tracking-tight text-ink">Support request</h2>
        <p className="m-0 mt-0.5 text-[12.5px] text-muted">
          Describe your issue to get an instant fix.
        </p>
      </div>

      {showForm ? (
        <div className="mt-4 rounded-2xl border border-hborder bg-surface p-4 shadow-h">
          <label className="mb-2 block text-[13px] font-semibold text-ink">
            What&apos;s the problem?
          </label>
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit();
            }}
            rows={4}
            placeholder={PLACEHOLDER}
            data-ms-editor="false"
            spellCheck={false}
            className="w-full resize-y rounded-xl border border-hborder bg-surface2 px-3.5 py-2.5 text-[13px] leading-normal text-ink outline-none placeholder:text-faint focus:border-hred"
          />
          <div className="mt-3 flex items-center justify-between gap-3">
            <span className="text-[12px] text-faint">⌘/Ctrl + Enter</span>
            <button
              onClick={submit}
              disabled={!input.trim()}
              className="rounded-[11px] bg-hred px-5 py-2.5 text-[14px] font-semibold text-white shadow-h transition hover:bg-hredStrong disabled:opacity-50"
            >
              Get help
            </button>
          </div>
        </div>
      ) : (
        <div className="mt-4 flex flex-col gap-3">
          {asked ? (
            <div className="rounded-xl border border-hborder bg-surface2 px-3.5 py-2.5 text-[12.5px] leading-snug text-muted">
              <span className="font-semibold text-ink">You asked:</span> {asked}
            </div>
          ) : null}

          {busy ? (
            <Analyzing />
          ) : result ? (
            <>
              {result.kind === "card" ? <SolutionCard card={result.card} /> : null}
              {result.kind === "handoff" ? (
                <Notice>
                  {result.message ? <p className="m-0 mb-1.5">{result.message}</p> : null}
                  Ticket <b>{result.ticketId}</b> created and handed to a support agent. Please hold
                  on a few minutes.
                </Notice>
              ) : null}
              {result.kind === "text" ? <Notice>{result.text}</Notice> : null}

              {result.kind === "card" ? (
                <div className="rounded-2xl border border-hborder bg-surface p-3.5 shadow-h">
                  <p className="m-0 mb-2.5 text-[13.5px] font-semibold text-ink">
                    Did these steps help?
                  </p>
                  <div className="flex gap-2.5">
                    <button
                      onClick={resolveOk}
                      className="flex-1 rounded-[11px] bg-okSoft px-3 py-2.5 text-[13px] font-semibold text-ok transition hover:brightness-105"
                    >
                      It&apos;s resolved
                    </button>
                    <button
                      onClick={escalate}
                      className="flex-1 rounded-[11px] bg-hredSoft px-3 py-2.5 text-[13px] font-semibold text-hred transition hover:brightness-105"
                    >
                      Need an agent
                    </button>
                  </div>
                </div>
              ) : null}

              <button
                onClick={reset}
                className="self-start rounded-[11px] border border-hborder bg-surface px-4 py-2 text-[13px] font-semibold text-muted transition-colors hover:border-hborderStrong hover:text-ink"
              >
                Ask another
              </button>
            </>
          ) : null}
        </div>
      )}
    </div>
  );
}

function Analyzing() {
  return (
    <div className="flex items-center gap-2.5 rounded-2xl border border-hborder bg-surface px-4 py-3.5 text-[13px] text-muted shadow-h">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-hborder border-t-hred" />
      Analyzing your issue…
    </div>
  );
}

function Notice({ children }: { children: React.ReactNode }) {
  return (
    <div className="rounded-2xl border border-hborder bg-surface px-4 py-3.5 text-[13.5px] leading-normal text-ink shadow-h">
      {children}
    </div>
  );
}
