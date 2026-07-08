"""Lõi chẩn đoán — port từ app.py cũ, bỏ Streamlit.

`load_model` trả None nếu thiếu GPU/torch/adapter → chạy DEMO mode từ ground truth
(vẫn trung thực, offline). `diagnose` chạy model 1 lần rồi dựng kết quả (res + difficulty +
rag) như `_diagnose` cũ trong app.py.

Engine ưu tiên **vLLM** (``init_vllm_engine``, nạp 1 lần ở FastAPI startup — xem
``app.py``'s lifespan) cho tốc độ decode + streaming từng token thật; nếu vLLM không cài
được / init lỗi / ``HONDA_ENGINE=transformers``, rơi về đường transformers/PEFT cũ (lazy,
nạp ở request đầu tiên) — vẫn closed-book offline, không phải serving layer.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from slm_coach.datagen.core import answer_for_complaint, assistant_content
from slm_coach.eval.rag import RagBaseline
from slm_coach.ground_truth import SYSTEM_PROMPT
from slm_coach.oracle import parse_output

from .constants import (
    ADAPTER,
    BASE,
    DEMO_CHUNK_CHARS,
    DEMO_CHUNK_DELAY_S,
    ENGINE,
    FORCE_DEMO,
    FOUR_BIT,
    MAX_NEW_TOKENS,
    RC_DIFFICULTY,
    VLLM_GPU_MEM_UTIL,
    VLLM_MAX_MODEL_LEN,
)

log = logging.getLogger("demo_web.diagnosis")

# Singleton model (nạp 1 lần) + lock: model.generate là blocking/nặng, chỉ chạy 1 lần/lượt.
_LOADED: tuple[object, object] | None = None
_LOAD_TRIED = False
_LOAD_LOCK = threading.Lock()
_GEN_LOCK = threading.Lock()
_RAG: RagBaseline | None = None

# vLLM (async engine, nạp 1 lần ở startup — xem init_vllm_engine). None => chưa init/lỗi/tắt.
_VLLM_ENGINE: Any | None = None
_VLLM_TOKENIZER: Any | None = None


def difficulty_of(rc: str | None) -> str:
    """'easy' | 'hard' | 'abstain' theo RC (doc §1b)."""
    return RC_DIFFICULTY.get(rc or "", "abstain")


def _merged_checkpoint_dir(adapter_dir: Path) -> Path:
    return adapter_dir.parent / f"{adapter_dir.name}-merged"


def _ensure_merged_checkpoint(adapter_dir: Path) -> Path:
    """Merge LoRA vào base weights 1 lần, cache lại trên đĩa — vLLM nạp thẳng checkpoint đã
    merge như 1 base model bình thường, KHÔNG dùng cơ chế LoRA của vLLM.

    Lý do: LoRA của vLLM cho kiến trúc hybrid linear-attention của Qwen3.5 (module tùy biến
    ``in_proj_a``/``in_proj_b``/...) còn non — đã kiểm chứng thực nghiệm rằng nó âm thầm bỏ
    qua các tên module không khớp ``packed_modules_mapping`` của vLLM thay vì báo lỗi, nên
    phần lớn hiệu ứng fine-tune biến mất mà không có cảnh báo nào (khớp issue đã biết
    vllm-project/vllm#38085). Merge sẵn tránh hoàn toàn lớp tương thích LoRA đó.
    """
    merged = _merged_checkpoint_dir(adapter_dir)
    if (merged / "config.json").exists():
        return merged
    import shutil

    import torch
    from huggingface_hub import hf_hub_download
    from peft import PeftModel
    from transformers import AutoModelForImageTextToText, AutoTokenizer

    log.info("merging LoRA adapter into base weights (1 lần, cache tại %s)", merged)
    # AutoModelForImageTextToText (not AutoModelForCausalLM) — the base checkpoint's declared
    # architecture is Qwen3_5ForConditionalGeneration (a VL wrapper); loading/saving through the
    # wrong Auto class here writes a text-only config.json vLLM's Qwen3.5 handler can't process
    # (it always expects the full multimodal config shape, even for text-only use).
    base = AutoModelForImageTextToText.from_pretrained(
        BASE, torch_dtype=torch.bfloat16, device_map="auto"
    )
    model = PeftModel.from_pretrained(base, str(adapter_dir)).merge_and_unload()
    tok = AutoTokenizer.from_pretrained(str(adapter_dir))
    merged.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(merged))
    tok.save_pretrained(str(merged))
    del model, base
    torch.cuda.empty_cache()
    # save_pretrained() above only wrote the text tokenizer — vLLM's multimodal processor
    # setup still needs the base checkpoint's (unused but required) image preprocessor config.
    preprocessor = hf_hub_download(BASE, "preprocessor_config.json")
    shutil.copy(preprocessor, merged / "preprocessor_config.json")
    return merged


async def init_vllm_engine() -> None:
    """Nạp engine vLLM 1 lần (gọi ở FastAPI startup — cần chạy trong event loop đang sống vì
    ``AsyncLLMEngine`` gắn với loop hiện tại). No-op nếu ``FORCE_DEMO``, ``HONDA_ENGINE`` không
    cho phép vLLM, package chưa cài, hoặc init lỗi — khi đó đường transformers/PEFT lazy cũ
    trong :func:`load_model` tự động đảm nhiệm thay (xem :func:`resolve_loaded`).
    """
    global _VLLM_ENGINE, _VLLM_TOKENIZER
    if FORCE_DEMO or ENGINE not in ("auto", "vllm"):
        return
    try:
        from transformers import AutoTokenizer
        from vllm import AsyncEngineArgs, AsyncLLMEngine

        adapter = Path(ADAPTER)
        model_source = BASE
        if adapter.exists():
            merged = await asyncio.to_thread(_ensure_merged_checkpoint, adapter)
            model_source = str(merged)

        engine = AsyncLLMEngine.from_engine_args(
            AsyncEngineArgs(
                model=model_source,
                dtype="bfloat16",
                gpu_memory_utilization=VLLM_GPU_MEM_UTIL,
                max_model_len=VLLM_MAX_MODEL_LEN,
                enable_prefix_caching=True,  # system prompt giống hệt mỗi request -> TTFT nhanh hơn
                max_num_seqs=4,  # demo chỉ 1 user cùng lúc, không cần dự phòng batch lớn
            )
        )
        tok = AutoTokenizer.from_pretrained(model_source)

        _VLLM_ENGINE, _VLLM_TOKENIZER = engine, tok
        log.info("vLLM engine loaded (model=%s)", model_source)
    except Exception as exc:  # noqa: BLE001 - any failure → fall back to transformers/DEMO
        log.warning(
            "vLLM engine not loaded (%s); falling back to transformers/DEMO", type(exc).__name__
        )
        _VLLM_ENGINE = None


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


def resolve_loaded() -> tuple[object, object] | None:
    """``loaded`` cho đường transformers — bỏ qua hoàn toàn nếu vLLM đã sẵn sàng (tránh nạp
    thêm 1 bản model transformers song song, tốn gấp đôi VRAM).
    """
    return None if _VLLM_ENGINE is not None else load_model()


def mode() -> str:
    """'SLM' nếu nạp được model (vLLM hoặc transformers), ngược lại 'DEMO'."""
    if _VLLM_ENGINE is not None:
        return "SLM"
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


def _generate_transformers(
    complaint: str, loaded: tuple[object, object] | None
) -> tuple[str, float, int]:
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
        # Ground truth sinh xong tức thì — thêm độ trễ giả để không lộ liễu là mock (khớp thời
        # gian với bản stream ở _generate_stream_transformers bên dưới).
        n_chunks = -(-len(text) // DEMO_CHUNK_CHARS)  # ceil division
        time.sleep(n_chunks * DEMO_CHUNK_DELAY_S)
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


def _generate_stream_transformers(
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
        # Ground truth sinh xong tức thì — giả lập hiệu ứng "đang gõ" bằng cách nhả từng đoạn
        # nhỏ kèm độ trễ, thay vì đẩy nguyên khối text ra 1 lần (nhìn rõ là giả/instant).
        for i in range(0, len(text), DEMO_CHUNK_CHARS):
            yield text[i : i + DEMO_CHUNK_CHARS]
            time.sleep(DEMO_CHUNK_DELAY_S)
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


def _vllm_prompt(complaint: str) -> str:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": complaint},
    ]
    return _VLLM_TOKENIZER.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)


async def _vllm_stage(
    prompt: str, stop_substr: str | None, max_tokens: int, out: dict[str, Any]
) -> AsyncIterator[str]:
    """Stream one vLLM generation stage; deltas are yielded, final text/hit/new_tokens land in
    ``out`` (async generators can't carry a ``return`` value like ``yield from`` can).
    """
    from vllm import SamplingParams

    sp = SamplingParams(
        temperature=0.0,
        max_tokens=max_tokens,
        stop=[stop_substr] if stop_substr else None,
        include_stop_str_in_output=True,
    )
    req_id = f"honda-{uuid.uuid4().hex}"
    prev = ""
    n_new = 0
    async for chunk in _VLLM_ENGINE.generate(prompt, sp, request_id=req_id):
        cur = chunk.outputs[0].text
        delta = cur[len(prev) :]
        prev = cur
        n_new = len(chunk.outputs[0].token_ids)
        if delta:
            yield delta
    out["text"] = prev
    out["hit"] = bool(stop_substr and prev.endswith(stop_substr))
    out["n_new"] = n_new


async def _generate_stream_vllm(complaint: str, result: dict[str, Any]) -> AsyncIterator[str]:
    """VLLM equivalent of :func:`_generate_stream_transformers` — same two-stage skip-artifacts
    splice, real per-token streaming via ``AsyncLLMEngine`` instead of a background thread.
    """
    t0 = time.perf_counter()
    base_prompt = _vllm_prompt(complaint)
    think_prefix = "<think>\n"
    yield think_prefix
    text = think_prefix

    stage1: dict[str, Any] = {}
    async for delta in _vllm_stage(
        base_prompt + think_prefix, '"artifacts"', MAX_NEW_TOKENS, stage1
    ):
        yield delta
    text += stage1["text"]
    new_tokens = stage1["n_new"]

    if stage1["hit"]:
        idx = text.rfind('"artifacts"')
        splice = ': {"rca_md": "", "work_order_md": "", "customer_email": "'
        text = text[: idx + len('"artifacts"')] + splice
        yield splice
        stage2: dict[str, Any] = {}
        async for delta in _vllm_stage(base_prompt + text, '"diagram_mermaid"', 400, stage2):
            yield delta
        new_tokens += stage2["n_new"]
        if stage2["hit"]:
            idx2 = stage2["text"].rfind('"diagram_mermaid"')
            trimmed = stage2["text"][:idx2].rstrip().rstrip(",").rstrip()
            tail = ', "diagram_mermaid": ""}}'
            text = text + trimmed + tail
        else:
            text += stage2["text"]

    result["text"] = text.strip()
    result["latency"] = time.perf_counter() - t0
    result["new_tokens"] = new_tokens


async def _generate_vllm(complaint: str) -> tuple[str, float, int]:
    """Non-streaming vLLM path: drain :func:`_generate_stream_vllm` and return the final tuple
    (same contract as :func:`_generate_transformers`).
    """
    result: dict[str, Any] = {}
    async for _delta in _generate_stream_vllm(complaint, result):
        pass
    return result["text"], result["latency"], result["new_tokens"]


async def generate(complaint: str, loaded: tuple[object, object] | None) -> tuple[str, float, int]:
    """Dispatch to vLLM (if the startup engine loaded) or the transformers/DEMO path."""
    if _VLLM_ENGINE is not None:
        return await _generate_vllm(complaint)
    return await asyncio.to_thread(_generate_transformers, complaint, loaded)


async def generate_stream(
    complaint: str, loaded: tuple[object, object] | None, result: dict[str, Any]
) -> AsyncIterator[str]:
    """Dispatch to vLLM (real per-token streaming) or bridge the transformers/DEMO sync
    generator onto the event loop without blocking it.
    """
    if _VLLM_ENGINE is not None:
        async for delta in _generate_stream_vllm(complaint, result):
            yield delta
        return

    queue: asyncio.Queue[Any] = asyncio.Queue()
    loop = asyncio.get_running_loop()
    sentinel = object()

    def _worker() -> None:
        try:
            for delta in _generate_stream_transformers(complaint, loaded, result):
                loop.call_soon_threadsafe(queue.put_nowait, delta)
        except Exception as exc:  # noqa: BLE001 - relayed to the async consumer below
            loop.call_soon_threadsafe(queue.put_nowait, exc)
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, sentinel)

    threading.Thread(target=_worker, daemon=True).start()
    while True:
        item = await queue.get()
        if item is sentinel:
            return
        if isinstance(item, Exception):
            raise item
        yield item


def _rag() -> RagBaseline:
    global _RAG
    if _RAG is None:
        _RAG = RagBaseline()
    return _RAG


def finalize(
    complaint: str, text: str, latency: float, demo: bool, new_tokens: int = 0
) -> dict[str, Any]:
    """Build the result dict (res + difficulty + rag) from generated text.

    Shared by the non-streaming (:func:`diagnose`) and streaming (SSE) request paths.
    ``new_tokens`` (0 in DEMO mode, where nothing is actually generated) feeds the
    ``tokens_per_s`` throughput figure logged alongside the ticket.
    """
    think, res = parse_output(text)
    rc = (res or {}).get("diagnosis", {}).get("leading_root_cause")
    difficulty = difficulty_of(rc)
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
        "difficulty": difficulty,
    }


async def diagnose(complaint: str) -> dict[str, Any]:
    """Chạy model 1 lần (non-streaming) → dựng result qua :func:`finalize`."""
    loaded = resolve_loaded()
    text, latency, new_tokens = await generate(complaint, loaded)
    if new_tokens:
        log.info(
            "generated %d tokens in %.2fs (%.1f tok/s)", new_tokens, latency, new_tokens / latency
        )
    demo = _VLLM_ENGINE is None and loaded is None
    return finalize(complaint, text, latency, demo, new_tokens)
