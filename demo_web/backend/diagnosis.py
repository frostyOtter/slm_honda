"""Lõi chẩn đoán — port từ app.py cũ, bỏ Streamlit.

`load_model` trả None nếu thiếu GPU/torch/adapter → chạy DEMO mode từ ground truth
(vẫn trung thực, offline). `diagnose` chạy model 1 lần rồi dựng kết quả (res + sub_cause +
difficulty + rag) như `_diagnose` cũ trong app.py.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any

from slm_coach.datagen.core import answer_for_complaint, assistant_content
from slm_coach.eval.rag import RagBaseline
from slm_coach.ground_truth import SYSTEM_PROMPT
from slm_coach.oracle import parse_output

from .constants import (
    _SUBCAUSE_CUES,
    ADAPTER,
    BASE,
    FORCE_DEMO,
    FOUR_BIT,
    MAX_NEW_TOKENS,
    SUBCAUSE_DIFFICULTY,
)

log = logging.getLogger("demo_web.diagnosis")

# Singleton model (nạp 1 lần) + lock: model.generate là blocking/nặng, chỉ chạy 1 lần/lượt.
_LOADED: tuple[object, object] | None = None
_LOAD_TRIED = False
_LOAD_LOCK = threading.Lock()
_GEN_LOCK = threading.Lock()
_RAG: RagBaseline | None = None


def mock_subcause(rc: str, complaint: str) -> str | None:
    """Đoán sub_cause (MOCK) từ RC + cue trong lời than. Fallback = sub_cause đầu của RC."""
    if rc not in SUBCAUSE_DIFFICULTY:
        return None
    low = (complaint or "").lower()
    for r, sc, kws in _SUBCAUSE_CUES:
        if r == rc and any(k in low for k in kws):
            return sc
    d = SUBCAUSE_DIFFICULTY[rc]
    pool = d["easy"] or d["hard"]
    return pool[0] if pool else None


def difficulty_of(rc: str, sub_cause: str | None) -> str:
    """'easy' | 'hard' | 'abstain' theo bảng sub_cause (doc §1b)."""
    if rc == "INSUFFICIENT_EVIDENCE" or not sub_cause:
        return "abstain"
    d = SUBCAUSE_DIFFICULTY.get(rc, {})
    if sub_cause in d.get("easy", []):
        return "easy"
    if sub_cause in d.get("hard", []):
        return "hard"
    return "abstain"


def load_model() -> tuple[object, object] | None:
    """Nạp base + adapter (1 lần). Trả None nếu thiếu GPU/torch/adapter → DEMO mode."""
    global _LOADED, _LOAD_TRIED
    if FORCE_DEMO:  # HONDA_DEMO=true → bỏ qua model, chẩn đoán từ ground truth
        return None
    if _LOAD_TRIED:
        return _LOADED
    with _LOAD_LOCK:
        if _LOAD_TRIED:
            return _LOADED
        _LOADED = _do_load_model()
        _LOAD_TRIED = True
    return _LOADED


def _do_load_model() -> tuple[object, object] | None:
    try:
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True

        from slm_coach.utils.deps import is_installed

        attn_impl = "flash_attention_2" if is_installed("flash_attn") else "sdpa"
        log.info("attention implementation: %s", attn_impl)

        if FOUR_BIT:
            bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16)
            base = AutoModelForCausalLM.from_pretrained(
                BASE, quantization_config=bnb, device_map="auto", attn_implementation=attn_impl
            )
        else:
            base = AutoModelForCausalLM.from_pretrained(
                BASE, torch_dtype=torch.bfloat16, device_map="auto", attn_implementation=attn_impl
            )
        adapter = Path(ADAPTER)
        if adapter.exists():
            model = PeftModel.from_pretrained(base, str(adapter)).eval()
            tok = AutoTokenizer.from_pretrained(str(adapter))
            if not FOUR_BIT:  # gộp LoRA vào base (bf16) → decode nhanh hơn ~1.85x
                model = model.merge_and_unload().eval()
        else:
            model, tok = base.eval(), AutoTokenizer.from_pretrained(BASE)
        log.info("model loaded (base=%s adapter=%s 4bit=%s)", BASE, ADAPTER, FOUR_BIT)
        return model, tok
    except Exception as exc:  # noqa: BLE001 - any failure → DEMO mode
        log.warning(
            "model not loaded (%s); running DEMO mode from ground truth", type(exc).__name__
        )
        return None


def mode() -> str:
    """'SLM' nếu nạp được model, ngược lại 'DEMO'."""
    return "DEMO" if load_model() is None else "SLM"


class _SubstringStop:
    """Transformers ``StoppingCriteria``: stop as soon as ``target`` appears in the decoded text.

    Only decodes a bounded trailing window of tokens each step (not the whole generation so
    far) — ``target`` is a short JSON key, so a window a few times its length is enough context
    to catch it even when it straddles a token boundary. Re-decoding the full sequence every
    step (as a naive version would) is O(n^2) over a long generation; this keeps it O(n).
    """

    def __init__(self, tok: Any, prompt_len: int, target: str) -> None:
        self.tok = tok
        self.prompt_len = prompt_len
        self.target = target
        self.hit = False
        self.window = max(64, 4 * len(target))

    def __call__(self, input_ids: Any, scores: Any, **kwargs: Any) -> bool:
        tail_start = max(self.prompt_len, input_ids.shape[1] - self.window)
        text = self.tok.decode(input_ids[0][tail_start:], skip_special_tokens=True)
        if self.target in text:
            self.hit = True
            return True
        return False


def generate(complaint: str, loaded: tuple[object, object] | None) -> tuple[str, float, int]:
    """Return (assistant_text, latency_s, new_tokens) — model nếu có, không thì ground-truth demo.

    ``new_tokens`` là tổng số token model thực sự sinh ra (qua mọi stage `gen_from`) — dùng để
    tính throughput (``new_tokens / latency_s``), tách biệt với ``latency_s`` vốn còn tính cả
    thời gian encode prompt / decode text.

    Skips generating ``artifacts.rca_md``/``work_order_md``/``diagram_mermaid`` (verbose markdown
    the demo UI never renders — see ``TicketDetail.tsx``/``SolutionCard.tsx``): stop right at the
    ``"artifacts"`` key, splice in empty placeholders for those three, then let the model keep
    writing ``customer_email`` for real (the one ``artifacts`` field the internal ticket view
    does display).
    """
    t0 = time.perf_counter()
    if loaded is None:
        case = answer_for_complaint(complaint)
        text = assistant_content(case.think, case.resolution)
        return text, time.perf_counter() - t0, 0
    import torch
    from transformers import StoppingCriteriaList

    model, tok = loaded
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": complaint},
    ]
    base_prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)

    def gen_from(full_prompt: str, stop_substr: str | None, max_new: int) -> tuple[str, bool, int]:
        enc = tok(full_prompt, return_tensors="pt").to(model.device)
        prompt_len = enc["input_ids"].shape[1]
        stopper = _SubstringStop(tok, prompt_len, stop_substr) if stop_substr else None
        criteria = StoppingCriteriaList([stopper]) if stopper else None
        with _GEN_LOCK, torch.no_grad():
            out = model.generate(
                **enc,
                max_new_tokens=max_new,
                do_sample=False,
                pad_token_id=tok.pad_token_id or tok.eos_token_id,
                stopping_criteria=criteria,
            )
        n_new = out.shape[1] - prompt_len
        piece = tok.decode(out[0][prompt_len:], skip_special_tokens=True)
        return piece, bool(stopper and stopper.hit), n_new

    # Force the reasoning branch: on unseen complaints the model sometimes skips <think> and
    # emits a truncated JSON (missing "diagnosis"). Seeding the open tag keeps it in-distribution.
    think_prefix = "<think>\n"
    stage1, hit_artifacts, n_new = gen_from(
        base_prompt + think_prefix, '"artifacts"', MAX_NEW_TOKENS
    )
    text = think_prefix + stage1
    new_tokens = n_new

    if hit_artifacts:
        idx = text.rfind('"artifacts"')
        text = (
            text[: idx + len('"artifacts"')]
            + ': {"rca_md": "", "work_order_md": "", "customer_email": "'
        )
        stage2, hit_mermaid, n_new2 = gen_from(base_prompt + text, '"diagram_mermaid"', 400)
        new_tokens += n_new2
        if hit_mermaid:
            idx2 = stage2.rfind('"diagram_mermaid"')
            stage2 = stage2[:idx2].rstrip().rstrip(",").rstrip()
            text = text + stage2 + ', "diagram_mermaid": ""}}'
        else:
            text = text + stage2

    return text.strip(), time.perf_counter() - t0, new_tokens


def generate_stream(
    complaint: str, loaded: tuple[object, object] | None, result: dict[str, Any]
) -> Any:
    """Yield incremental text deltas while generating; fill ``result`` when done.

    Mirrors :func:`generate` (same two-stage skip-artifacts logic, same "text is `latency`/
    `new_tokens`" contract) but streams token-by-token via ``TextIteratorStreamer`` instead of
    blocking until the full output is ready. Callers must exhaust the generator, then read
    ``result["text"]`` / ``result["latency"]`` / ``result["new_tokens"]``.
    """
    t0 = time.perf_counter()
    if loaded is None:
        case = answer_for_complaint(complaint)
        text = assistant_content(case.think, case.resolution)
        chunk = 40
        for i in range(0, len(text), chunk):
            yield text[i : i + chunk]
        result["text"] = text
        result["latency"] = time.perf_counter() - t0
        result["new_tokens"] = 0
        return

    from threading import Thread

    import torch
    from transformers import StoppingCriteriaList, TextIteratorStreamer

    model, tok = loaded
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": complaint},
    ]
    base_prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)

    def gen_from_stream(full_prompt: str, stop_substr: str | None, max_new: int) -> Any:
        enc = tok(full_prompt, return_tensors="pt").to(model.device)
        prompt_len = enc["input_ids"].shape[1]
        stopper = _SubstringStop(tok, prompt_len, stop_substr) if stop_substr else None
        criteria = StoppingCriteriaList([stopper]) if stopper else None
        streamer = TextIteratorStreamer(tok, skip_prompt=True, skip_special_tokens=True)
        gen_kwargs = dict(
            **enc,
            max_new_tokens=max_new,
            do_sample=False,
            pad_token_id=tok.pad_token_id or tok.eos_token_id,
            stopping_criteria=criteria,
            streamer=streamer,
        )

        def _run() -> None:
            with torch.no_grad():
                model.generate(**gen_kwargs)

        thread = Thread(target=_run, daemon=True)
        thread.start()
        piece_text = ""
        for delta in streamer:
            piece_text += delta
            yield delta
        thread.join()
        n_new = len(tok(piece_text, add_special_tokens=False)["input_ids"])
        return piece_text, bool(stopper and stopper.hit), n_new

    # Non-blocking: model.generate() runs in a background Thread we don't control the
    # lifetime of (HF has no mid-generation cancel hook), so a request whose client goes away
    # mid-stream can't be killed — it keeps running and holding the lock until it naturally
    # finishes. Blocking here would leave any other request hanging silently for that whole
    # time with zero bytes sent; fail fast instead so the caller gets an immediate, clear error.
    if not _GEN_LOCK.acquire(blocking=False):
        raise RuntimeError("Model is busy with another request — please try again shortly.")
    try:
        think_prefix = "<think>\n"
        yield think_prefix
        text = think_prefix
        stage1, hit_artifacts, new_tokens = yield from gen_from_stream(
            base_prompt + think_prefix, '"artifacts"', MAX_NEW_TOKENS
        )
        text += stage1

        if hit_artifacts:
            idx = text.rfind('"artifacts"')
            splice = ': {"rca_md": "", "work_order_md": "", "customer_email": "'
            text = text[: idx + len('"artifacts"')] + splice
            yield splice
            stage2, hit_mermaid, n_new2 = yield from gen_from_stream(
                base_prompt + text, '"diagram_mermaid"', 400
            )
            new_tokens += n_new2
            if hit_mermaid:
                idx2 = stage2.rfind('"diagram_mermaid"')
                stage2 = stage2[:idx2].rstrip().rstrip(",").rstrip()
                tail = ', "diagram_mermaid": ""}}'
                text = text + stage2 + tail
                yield stage2 + tail
            else:
                text += stage2
                yield stage2
    finally:
        _GEN_LOCK.release()

    result["text"] = text.strip()
    result["latency"] = time.perf_counter() - t0
    result["new_tokens"] = new_tokens


def _rag() -> RagBaseline:
    global _RAG
    if _RAG is None:
        _RAG = RagBaseline()
    return _RAG


def finalize(
    complaint: str, text: str, latency: float, demo: bool, new_tokens: int = 0
) -> dict[str, Any]:
    """Build the result dict (res + mock sub_cause/difficulty + rag) from generated text.

    Shared by the non-streaming (:func:`diagnose`) and streaming (SSE) request paths.
    ``new_tokens`` (0 in DEMO mode, where nothing is actually generated) feeds the
    ``tokens_per_s`` throughput figure logged alongside the ticket.
    """
    think, res = parse_output(text)
    rc = (res or {}).get("diagnosis", {}).get("leading_root_cause")
    sub_cause = mock_subcause(rc, complaint) if rc else None
    difficulty = difficulty_of(rc, sub_cause)
    tokens_per_s = new_tokens / latency if new_tokens and latency > 0 else None
    return {
        "complaint": complaint,
        "text": text,
        "think": think,
        "res": res,
        "rag": _rag().predict(complaint),
        "latency": latency,
        "new_tokens": new_tokens,
        "tokens_per_s": tokens_per_s,
        "demo": demo,
        "sub_cause": sub_cause,
        "difficulty": difficulty,
    }


def diagnose(complaint: str) -> dict[str, Any]:
    """Chạy model 1 lần (non-streaming) → dựng result qua :func:`finalize`."""
    loaded = load_model()
    text, latency, new_tokens = generate(complaint, loaded)
    if new_tokens:
        log.info(
            "generated %d tokens in %.2fs (%.1f tok/s)", new_tokens, latency, new_tokens / latency
        )
    return finalize(complaint, text, latency, loaded is None, new_tokens)
