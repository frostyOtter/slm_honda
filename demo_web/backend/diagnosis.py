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

        if FOUR_BIT:
            bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16)
            base = AutoModelForCausalLM.from_pretrained(
                BASE, quantization_config=bnb, device_map="auto"
            )
        else:
            base = AutoModelForCausalLM.from_pretrained(
                BASE, torch_dtype=torch.bfloat16, device_map="auto"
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

    Decoding every step is extra work, but far cheaper than generating the (unused)
    ``rca_md``/``work_order_md``/``diagram_mermaid`` markdown it lets us skip.
    """

    def __init__(self, tok: Any, prompt_len: int, target: str) -> None:
        self.tok = tok
        self.prompt_len = prompt_len
        self.target = target
        self.hit = False

    def __call__(self, input_ids: Any, scores: Any, **kwargs: Any) -> bool:
        text = self.tok.decode(input_ids[0][self.prompt_len :], skip_special_tokens=True)
        if self.target in text:
            self.hit = True
            return True
        return False


def generate(complaint: str, loaded: tuple[object, object] | None) -> tuple[str, float]:
    """Return (assistant_text, latency_s). Dùng model nếu có, ngược lại ground-truth demo.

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
        return text, time.perf_counter() - t0
    import torch
    from transformers import StoppingCriteriaList

    model, tok = loaded
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": complaint},
    ]
    base_prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)

    def gen_from(full_prompt: str, stop_substr: str | None, max_new: int) -> tuple[str, bool]:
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
        piece = tok.decode(out[0][prompt_len:], skip_special_tokens=True)
        return piece, bool(stopper and stopper.hit)

    # Force the reasoning branch: on unseen complaints the model sometimes skips <think> and
    # emits a truncated JSON (missing "diagnosis"). Seeding the open tag keeps it in-distribution.
    think_prefix = "<think>\n"
    stage1, hit_artifacts = gen_from(base_prompt + think_prefix, '"artifacts"', MAX_NEW_TOKENS)
    text = think_prefix + stage1

    if hit_artifacts:
        idx = text.rfind('"artifacts"')
        text = (
            text[: idx + len('"artifacts"')]
            + ': {"rca_md": "", "work_order_md": "", "customer_email": "'
        )
        stage2, hit_mermaid = gen_from(base_prompt + text, '"diagram_mermaid"', 400)
        if hit_mermaid:
            idx2 = stage2.rfind('"diagram_mermaid"')
            stage2 = stage2[:idx2].rstrip().rstrip(",").rstrip()
            text = text + stage2 + ', "diagram_mermaid": ""}}'
        else:
            text = text + stage2

    return text.strip(), time.perf_counter() - t0


def _rag() -> RagBaseline:
    global _RAG
    if _RAG is None:
        _RAG = RagBaseline()
    return _RAG


def finalize(complaint: str, text: str, latency: float, demo: bool) -> dict[str, Any]:
    """Build the result dict (res + mock sub_cause/difficulty + rag) from generated text.

    Shared by the non-streaming (:func:`diagnose`) and streaming (SSE) request paths.
    """
    think, res = parse_output(text)
    rc = (res or {}).get("diagnosis", {}).get("leading_root_cause")
    sub_cause = mock_subcause(rc, complaint) if rc else None
    difficulty = difficulty_of(rc, sub_cause)
    return {
        "complaint": complaint,
        "text": text,
        "think": think,
        "res": res,
        "rag": _rag().predict(complaint),
        "latency": latency,
        "demo": demo,
        "sub_cause": sub_cause,
        "difficulty": difficulty,
    }


def diagnose(complaint: str) -> dict[str, Any]:
    """Chạy model 1 lần (non-streaming) → dựng result qua :func:`finalize`."""
    loaded = load_model()
    text, latency = generate(complaint, loaded)
    return finalize(complaint, text, latency, loaded is None)
