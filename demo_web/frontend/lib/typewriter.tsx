"use client";

import { useEffect, useState } from "react";

// Tốc độ gõ dùng chung cho mọi câu trả lời phía khách hàng (chat text, handoff, SolutionCard).
// Gõ theo TỪNG CỤM TỪ (word chunk), không phải từng ký tự — một câu dài xuất hiện theo nhịp
// từ nối từ giống streaming token thật (ChatGPT/Claude), tránh cảm giác "đánh máy" nhi nhích
// từng chữ cái. Tốc độ trung bình (~5.5 ký tự/từ ÷ WORD_TICK_MS) giữ tương đương nhịp cũ.
const WORD_TICK_MS = 150;
const AVG_CHARS_PER_WORD = 5.5;

/** Vị trí trong `text` ngay sau từ tiếp theo (kèm khoảng trắng theo sau nó), tính từ `from`. */
function nextWordBoundary(text: string, from: number): number {
  let i = from;
  const len = text.length;
  while (i < len && !/\s/.test(text[i])) i++;
  while (i < len && /\s/.test(text[i])) i++;
  return i;
}

/** Thời gian (ms) để gõ xong một đoạn dài `len` ký tự — dùng để chờ 1 khung gõ xong hẳn rồi
 * mới cho khung tiếp theo xuất hiện (thay vì 1 độ trễ cố định không khớp độ dài text thật). */
export function typingDurationMs(len: number): number {
  return Math.ceil(len / AVG_CHARS_PER_WORD) * WORD_TICK_MS;
}

/** Gõ dần một danh sách đoạn text theo thứ tự (đoạn sau chỉ bắt đầu khi đoạn trước gõ xong). */
export function useTypewriter(segments: string[], depsKey: unknown) {
  const lengths = segments.map((s) => s.length);
  const total = lengths.reduce((a, b) => a + b, 0);
  const joined = segments.join("");
  const [revealed, setRevealed] = useState(0);

  useEffect(() => {
    setRevealed(0);
    if (total <= 0) return;
    const id = setInterval(() => {
      setRevealed((n) => {
        if (n >= total) {
          clearInterval(id);
          return total;
        }
        const next = nextWordBoundary(joined, n);
        if (next >= total) clearInterval(id);
        return next;
      });
    }, WORD_TICK_MS);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [depsKey, total]);

  const offsets: number[] = [];
  lengths.reduce((acc, len) => {
    offsets.push(acc);
    return acc + len;
  }, 0);
  const shownLens = lengths.map((len, i) => Math.max(0, Math.min(len, revealed - offsets[i])));
  const activeIdx = shownLens.findIndex((v, i) => v < lengths[i]);

  return { shownLens, activeIdx };
}

/** Caret mảnh, chớp dứt khoát — giống con trỏ văn bản thật thay vì khối đặc mờ dần. */
export function Cursor() {
  return (
    <span className="caret-blink ml-px inline-block h-[1em] w-[2px] -translate-y-[1px] align-middle bg-ink" />
  );
}
