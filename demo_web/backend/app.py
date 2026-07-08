"""FastAPI backend cho demo Honda Entitlement Resolver (tầng demo, KHÔNG phải inference-runtime).

Tái dùng lõi chẩn đoán trong `slm_coach` (giống app.py Streamlit cũ) và phục vụ frontend Next.js.
Không có LLM judge; scoring/oracle không nằm trong đường phục vụ này.

Chạy:  uv run uvicorn demo_web.backend.app:app --host 127.0.0.1 --port 17071
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse

from .constants import ADAPTER, BASE, GREETING, RC_LABEL
from .diagnosis import diagnose, finalize, generate_stream, init_vllm_engine, mode, resolve_loaded
from .schemas import (
    ConfigResponse,
    CustomerCard,
    DiagnoseRequest,
    DiagnoseResponse,
    EscalateRequest,
    TicketCreated,
    TicketPatch,
    TicketSummary,
)
from .tickets import get_ticket, load_tickets, log_case, update_ticket

log = logging.getLogger("demo_web.app")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Nạp engine vLLM (nếu bật) trước khi phục vụ request — bắt buộc vì ``AsyncLLMEngine``
    gắn với event loop đang chạy lúc khởi tạo, không thể nạp lazy trong 1 sync endpoint
    (chạy ở thread pool, không có loop). Không ảnh hưởng đường transformers/PEFT cũ, vẫn lazy
    ở request đầu tiên khi vLLM tắt/lỗi.
    """
    await init_vllm_engine()
    yield


app = FastAPI(title="Honda Entitlement Resolver — Demo API", version="1.0", lifespan=lifespan)

#: Cache ca chẩn đoán DỄ đang chờ khách phản hồi (mirror st.session_state["cust_active"]).
#: Bộ nhớ tạm — mất khi restart, chấp nhận được cho demo.
_PENDING: dict[str, dict[str, Any]] = {}

#: Câu chuyển nội bộ khi ca KHÓ/abstain (TH2) hoặc parse lỗi (UI tiếng Anh).
_HANDOFF_MSG = (
    "Thanks. This case needs our technical team to check the backend, so we've "
    "created a ticket and handed it to a support agent."
)


def _build_card(res: dict[str, Any]) -> CustomerCard:
    """Dựng thẻ giải pháp cho khách từ resolution package."""
    diag = res.get("diagnosis", {})
    lead = diag.get("leading_root_cause", "?")
    steps = [
        {
            "tier": s.get("tier"),
            "action": s.get("action", ""),
            "expected_time": s.get("expected_time", ""),
        }
        for s in (res.get("customer_self_service") or [])
    ]
    return CustomerCard(
        rc_label=RC_LABEL.get(lead, lead),
        why_plain=res.get("why_plain", "—") or "—",
        eta_ttr=res.get("eta_ttr"),
        steps=steps,  # type: ignore[arg-type]
    )


@app.get("/api/config", response_model=ConfigResponse)
def get_config() -> ConfigResponse:
    """Chế độ chạy (DEMO/SLM) + base/adapter + câu chào."""
    return ConfigResponse(mode=mode(), base=BASE, adapter=ADAPTER, greeting=GREETING)


def _route(result: dict[str, Any]) -> DiagnoseResponse:
    """Phân loại PP4: ca DỄ → thẻ giải pháp (chờ khách); KHÓ/abstain/parse-lỗi → tạo phiếu ngay."""
    raw = result.get("text")
    if result["res"] is None:  # model trả output không parse được → chuyển nội bộ
        result["origin"] = "direct"
        tid = log_case(result)
        return DiagnoseResponse(
            outcome="handoff",
            ticket_id=tid,
            message=("Sorry, we couldn't read your request. We'll hand this to a support agent."),
            raw_output=raw,
        )

    if result["difficulty"] == "easy":  # GĐ1: trả thẻ + chờ khách phản hồi (TH1/TH3)
        did = uuid.uuid4().hex
        _PENDING[did] = result
        return DiagnoseResponse(
            outcome="card", diagnosis_id=did, card=_build_card(result["res"]), raw_output=raw
        )

    # khó/abstain → chuyển nội bộ ngay (TH2)
    result["origin"] = "direct"
    tid = log_case(result)
    return DiagnoseResponse(outcome="handoff", ticket_id=tid, message=_HANDOFF_MSG, raw_output=raw)


@app.post("/api/diagnose", response_model=DiagnoseResponse)
async def post_diagnose(req: DiagnoseRequest) -> DiagnoseResponse:
    """Non-streaming: chờ model sinh xong toàn bộ rồi trả 1 lần."""
    complaint = (req.complaint or "").strip()
    if not complaint:
        raise HTTPException(status_code=422, detail="complaint rỗng")
    return _route(await diagnose(complaint))


@app.post("/api/diagnose/stream")
async def post_diagnose_stream(req: DiagnoseRequest) -> StreamingResponse:
    """Streaming (SSE): phát từng mảnh text khi model sinh ra.

    Kết thúc bằng event `done` chứa cùng payload PP4 (card/handoff) như ``/api/diagnose``
    không-streaming.
    """
    complaint = (req.complaint or "").strip()
    if not complaint:
        raise HTTPException(status_code=422, detail="complaint rỗng")

    async def event_gen() -> AsyncIterator[str]:
        loaded = resolve_loaded()
        result: dict[str, Any] = {}
        try:
            async for delta in generate_stream(complaint, loaded, result):
                yield f"event: delta\ndata: {json.dumps(delta)}\n\n"
        except RuntimeError as exc:
            yield f"event: error\ndata: {json.dumps(str(exc))}\n\n"
            return
        final = finalize(
            complaint, result["text"], result["latency"], mode() == "DEMO", result["new_tokens"]
        )
        routed = _route(final)
        yield f"event: done\ndata: {routed.model_dump_json()}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@app.post("/api/tickets", response_model=TicketCreated)
def post_ticket(req: EscalateRequest) -> TicketCreated:
    """Leo thang (TH3): tạo phiếu nội bộ từ ca chẩn đoán đã cache."""
    result = _PENDING.pop(req.diagnosis_id, None)
    if result is None:
        raise HTTPException(status_code=404, detail="diagnosis_id không tồn tại hoặc đã dùng")
    result["origin"] = req.origin
    tid = log_case(result)
    return TicketCreated(ticket_id=tid)


@app.get("/api/tickets", response_model=list[TicketSummary])
def list_tickets() -> list[TicketSummary]:
    """Hàng đợi phiếu lỗi (mới nhất lên đầu)."""
    rows = list(reversed(load_tickets()))
    return [
        TicketSummary(
            ticket_id=r.get("ticket_id", "?"),
            ts=r.get("ts", "") or "",
            status=r.get("status", "pending") or "pending",
            difficulty=r.get("difficulty"),
            root_cause=r.get("root_cause"),
            override_rc=r.get("override_rc"),
            runbook_id=r.get("runbook_id"),
            complaint=r.get("complaint", "") or "",
            customer=r.get("customer") or {},
        )
        for r in rows
    ]


@app.get("/api/tickets/{ticket_id}")
def get_ticket_detail(ticket_id: str) -> dict[str, Any]:
    """Chi tiết đầy đủ 1 phiếu."""
    t = get_ticket(ticket_id)
    if t is None:
        raise HTTPException(status_code=404, detail="ticket không tồn tại")
    return t


@app.patch("/api/tickets/{ticket_id}")
def patch_ticket(ticket_id: str, patch: TicketPatch) -> dict[str, Any]:
    """Cập nhật trạng thái / ghi đè RC."""
    changes = {k: v for k, v in patch.model_dump().items() if v is not None}
    if not changes:
        raise HTTPException(status_code=422, detail="không có trường nào để cập nhật")
    updated = update_ticket(ticket_id, **changes)
    if updated is None:
        raise HTTPException(status_code=404, detail="ticket không tồn tại")
    return updated
