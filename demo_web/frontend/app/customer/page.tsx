"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { AppConfig, CustomerCard } from "@/lib/types";
import SolutionCard from "@/components/SolutionCard";

type Msg =
  | { role: "user"; text: string }
  | { role: "assistant"; kind: "text"; text: string }
  | { role: "assistant"; kind: "card"; card: CustomerCard }
  | { role: "assistant"; kind: "handoff"; ticketId: string };

// Chỉ hiện phần `customer_email` khi stream — think/JSON thô là nội bộ, không hợp UX khách hàng.
const EMAIL_KEY = '"customer_email": "';

function extractStreamPreview(raw: string): string {
  const idx = raw.lastIndexOf(EMAIL_KEY);
  if (idx === -1) return "";
  return raw
    .slice(idx + EMAIL_KEY.length)
    .replace(/\\n/g, "\n")
    .replace(/"\s*[,}]?\s*$/, "");
}

export default function CustomerPage() {
  const [cfg, setCfg] = useState<AppConfig | null>(null);
  const [started, setStarted] = useState(false);
  const [chat, setChat] = useState<Msg[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [streamRaw, setStreamRaw] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.config().then(setCfg).catch(() => setCfg(null));
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chat, busy, streamRaw]);

  function start() {
    setStarted(true);
    setChat([
      {
        role: "assistant",
        kind: "text",
        text: cfg?.greeting ?? "Hi! Tell me what issue you're running into.",
      },
    ]);
    setActiveId(null);
  }

  function reset() {
    setChat([
      {
        role: "assistant",
        kind: "text",
        text: cfg?.greeting ?? "Hi! Tell me what issue you're running into.",
      },
    ]);
    setActiveId(null);
  }

  async function send() {
    const text = input.trim();
    if (!text || busy) return;
    setInput("");
    setChat((c) => [...c, { role: "user", text }]);
    setActiveId(null);
    setBusy(true);
    setStreamRaw("");
    try {
      const r = await api.diagnoseStream(text, (delta) => {
        setStreamRaw((s) => s + delta);
      });
      if (r.outcome === "card" && r.card) {
        setChat((c) => [...c, { role: "assistant", kind: "card", card: r.card! }]);
        setActiveId(r.diagnosis_id);
      } else {
        if (r.message) {
          setChat((c) => [...c, { role: "assistant", kind: "text", text: r.message! }]);
        }
        if (r.ticket_id) {
          setChat((c) => [...c, { role: "assistant", kind: "handoff", ticketId: r.ticket_id! }]);
        }
      }
    } catch (e) {
      setChat((c) => [
        ...c,
        { role: "assistant", kind: "text", text: `⚠️ Connection error: ${(e as Error).message}` },
      ]);
    } finally {
      setBusy(false);
      setStreamRaw("");
    }
  }

  function resolveOk() {
    setChat((c) => [
      ...c,
      { role: "assistant", kind: "text", text: "Awesome! Glad the issue is sorted. 🎉" },
    ]);
    setActiveId(null);
  }

  async function escalate() {
    if (!activeId) return;
    const id = activeId;
    setActiveId(null);
    setBusy(true);
    try {
      const r = await api.escalate(id);
      setChat((c) => [...c, { role: "assistant", kind: "handoff", ticketId: r.ticket_id }]);
    } catch (e) {
      setChat((c) => [
        ...c,
        { role: "assistant", kind: "text", text: `⚠️ Error: ${(e as Error).message}` },
      ]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-[560px]">
      {/* Header chat */}
      <div className="flex items-center justify-between gap-3">
        <div className="flex flex-1 items-center gap-3 rounded-2xl bg-gradient-to-br from-hred to-hredStrong px-4 py-4 text-white shadow-h">
          <div className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-white/20 text-[22px]">
            🤖
          </div>
          <div>
            <div className="text-[16px] font-bold tracking-tight">Honda Support Assistant</div>
            <div className="mt-0.5 flex items-center gap-2 text-[12.5px] opacity-90">
              <span className="h-2 w-2 rounded-full bg-green-400 shadow-[0_0_0_3px_rgba(74,222,128,0.3)]" />
              Online · instant replies
            </div>
          </div>
        </div>
        {started ? (
          <button
            onClick={reset}
            className="shrink-0 rounded-[11px] border border-hborder bg-surface px-3 py-2 text-[13px] font-semibold text-muted transition-colors hover:border-hborderStrong hover:text-ink"
          >
            🗑️ New
          </button>
        ) : null}
      </div>

      {!started ? (
        <div className="mt-6 rounded-2xl border border-hborder bg-surface p-6 text-center shadow-h">
          <p className="mb-4 text-[14px] text-muted">
            Press <b className="text-ink">Start</b> to chat with the Honda support assistant.
          </p>
          <button
            onClick={start}
            className="rounded-[11px] bg-hred px-5 py-2.5 text-[14px] font-semibold text-white shadow-h transition hover:bg-hredStrong"
          >
            ▶️ Start
          </button>
        </div>
      ) : (
        <>
          <div className="mt-4 flex flex-col gap-3.5">
            {chat.map((m, i) => (
              <MessageRow key={i} m={m} />
            ))}
            {busy ? <Typing preview={extractStreamPreview(streamRaw)} /> : null}

            {activeId && !busy ? (
              <div className="rounded-2xl border border-hborder bg-surface p-3.5 shadow-h">
                <p className="m-0 mb-2.5 text-[13.5px] font-semibold text-ink">
                  Did these steps help?
                </p>
                <div className="flex gap-2.5">
                  <button
                    onClick={resolveOk}
                    className="flex-1 rounded-[11px] bg-okSoft px-3 py-2.5 text-[13px] font-semibold text-ok transition hover:brightness-105"
                  >
                    ✅ It's resolved
                  </button>
                  <button
                    onClick={escalate}
                    className="flex-1 rounded-[11px] bg-hredSoft px-3 py-2.5 text-[13px] font-semibold text-hred transition hover:brightness-105"
                  >
                    ❌ Need an agent
                  </button>
                </div>
              </div>
            ) : null}
            <div ref={bottomRef} />
          </div>

          {/* Ô nhập */}
          <div className="mt-4 flex items-center gap-2.5 rounded-2xl border border-hborder bg-surface p-3 shadow-h">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") send();
              }}
              placeholder="Describe your issue…"
              className="flex-1 rounded-full border border-hborder bg-surface2 px-4 py-2.5 text-[13px] text-ink outline-none placeholder:text-faint focus:border-hred"
            />
            <button
              onClick={send}
              disabled={busy}
              aria-label="Send"
              className="grid h-[38px] w-[38px] shrink-0 place-items-center rounded-full bg-hred text-[16px] text-white transition hover:bg-hredStrong disabled:opacity-50"
            >
              ➤
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function MessageRow({ m }: { m: Msg }) {
  if (m.role === "user") {
    return (
      <div className="flex max-w-[88%] flex-row-reverse gap-2 self-end">
        <div className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-hredSoft text-[14px]">
          🧑
        </div>
        <div className="rounded-2xl rounded-tr-sm bg-hred px-3 py-2.5 text-[13.5px] text-white shadow-h">
          {m.text}
        </div>
      </div>
    );
  }
  if (m.kind === "card") {
    return <div className="w-[96%] self-start">{<SolutionCard card={m.card} />}</div>;
  }
  const body =
    m.kind === "handoff" ? (
      <>
        ✅ Ticket <b>{m.ticketId}</b> created and handed to a support agent. Please hold on a few
        minutes.
      </>
    ) : (
      m.text
    );
  return (
    <div className="flex max-w-[88%] gap-2 self-start">
      <div className="grid h-7 w-7 shrink-0 place-items-center rounded-full border border-hborder bg-surface2 text-[14px]">
        🤖
      </div>
      <div className="rounded-2xl rounded-tl-sm border border-hborder bg-surface px-3 py-2.5 text-[13.5px] text-ink shadow-h">
        {body}
      </div>
    </div>
  );
}

function Typing({ preview }: { preview: string }) {
  return (
    <div className="flex max-w-[88%] gap-2 self-start">
      <div className="grid h-7 w-7 shrink-0 place-items-center rounded-full border border-hborder bg-surface2 text-[14px]">
        🤖
      </div>
      {preview ? (
        <div className="whitespace-pre-wrap rounded-2xl rounded-tl-sm border border-hborder bg-surface px-3 py-2.5 text-[13.5px] text-ink shadow-h">
          {preview}
          <span className="ml-0.5 inline-block h-3.5 w-1.5 animate-pulse bg-faint align-middle" />
        </div>
      ) : (
        <div className="flex items-center gap-1 rounded-2xl rounded-tl-sm border border-hborder bg-surface px-4 py-3 shadow-h">
          <Dot delay="0ms" />
          <Dot delay="150ms" />
          <Dot delay="300ms" />
        </div>
      )}
    </div>
  );
}

function Dot({ delay }: { delay: string }) {
  return (
    <span
      className="h-1.5 w-1.5 animate-bounce rounded-full bg-faint"
      style={{ animationDelay: delay }}
    />
  );
}
