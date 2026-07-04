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


def generate(complaint: str, loaded: tuple[object, object] | None) -> tuple[str, float]:
    """Return (assistant_text, latency_s). Dùng model nếu có, ngược lại ground-truth demo."""
    t0 = time.perf_counter()
    if loaded is None:
        case = answer_for_complaint(complaint)
        text = assistant_content(case.think, case.resolution)
        return text, time.perf_counter() - t0
    import torch

    model, tok = loaded
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": complaint},
    ]
    prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    enc = tok(prompt, return_tensors="pt").to(model.device)
    with _GEN_LOCK, torch.no_grad():
        out = model.generate(
            **enc,
            max_new_tokens=MAX_NEW_TOKENS,
            do_sample=False,
            pad_token_id=tok.pad_token_id or tok.eos_token_id,
        )
    text = tok.decode(out[0][enc["input_ids"].shape[1] :], skip_special_tokens=True).strip()
    return text, time.perf_counter() - t0


def _rag() -> RagBaseline:
    global _RAG
    if _RAG is None:
        _RAG = RagBaseline()
    return _RAG


def diagnose(complaint: str) -> dict[str, Any]:
    """Chạy model 1 lần → dựng result (res + mock sub_cause/difficulty + rag)."""
    loaded = load_model()
    text, latency = generate(complaint, loaded)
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
        "demo": loaded is None,
        "sub_cause": sub_cause,
        "difficulty": difficulty,
    }
