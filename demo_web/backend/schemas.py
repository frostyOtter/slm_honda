"""Pydantic models cho API demo (mirror ở frontend qua lib/types.ts)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class ConfigResponse(BaseModel):
    """Thông tin chế độ chạy hiển thị ở header."""

    mode: Literal["DEMO", "SLM"]
    base: str
    adapter: str
    greeting: str


class DiagnoseRequest(BaseModel):
    """Lời than của khách."""

    complaint: str


class CardStep(BaseModel):
    """1 bước tự xử lý cho khách."""

    tier: int | None = None
    action: str
    expected_time: str = ""


class CustomerCard(BaseModel):
    """Thẻ giải pháp hiển thị trong chat (GĐ1, ca DỄ)."""

    rc_label: str
    why_plain: str
    eta_ttr: str | None = None
    steps: list[CardStep] = []


class DiagnoseResponse(BaseModel):
    """Kết quả phân loại PP4: 'card' (chờ khách phản hồi) hoặc 'handoff' (đã tạo phiếu)."""

    outcome: Literal["card", "handoff"]
    diagnosis_id: str | None = None
    card: CustomerCard | None = None
    ticket_id: str | None = None
    message: str | None = None
    #: Văn bản model sinh nguyên văn (`<think>` + JSON chưa parse) — chỉ để debug qua /docs,
    #: frontend không hiển thị (không hợp UX khách hàng, xem `TicketDetail`/`SolutionCard`).
    raw_output: str | None = None


class EscalateRequest(BaseModel):
    """Leo thang (TH3): tạo phiếu nội bộ từ ca chẩn đoán đã cache."""

    diagnosis_id: str
    origin: Literal["escalated", "direct"] = "escalated"


class TicketCreated(BaseModel):
    """Phiếu vừa tạo."""

    ticket_id: str


class TicketPatch(BaseModel):
    """Cập nhật phiếu: trạng thái hoặc ghi đè RC."""

    status: Literal["pending", "done"] | None = None
    override_rc: str | None = None


class TicketSummary(BaseModel):
    """Dòng tóm tắt cho hàng đợi (trang Nội bộ)."""

    ticket_id: str
    ts: str = ""
    status: str = "pending"
    difficulty: str | None = None
    root_cause: str | None = None
    override_rc: str | None = None
    runbook_id: str | None = None
    complaint: str = ""
    customer: dict[str, Any] = {}
