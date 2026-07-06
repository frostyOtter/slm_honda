"""Kho phiếu lỗi (cases.jsonl) — port từ app.py cũ, bỏ phụ thuộc Streamlit.

Giữ nguyên định dạng bản ghi để dữ liệu tương thích với phiếu đã tạo trước đó.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

from .constants import ADAPTER, BASE, CASE_LOG

log = logging.getLogger("demo_web.tickets")

#: Mock khách hàng (dữ liệu GIẢ cho demo — model closed-book không có thông tin khách thật).
MOCK_CUSTOMERS: list[dict[str, str]] = [
    {
        "name": "Nguyễn Văn An",
        "company": "Cty Sao Việt",
        "vehicle": "Honda CR-V Touring 2025",
        "vin": "1HGRW2H8XNL000123",
        "region": "US-West",
    },
    {
        "name": "Trần Thị Bình",
        "company": "Khách cá nhân",
        "vehicle": "Honda Accord 2024",
        "vin": "1HGCV1F3XLA004567",
        "region": "US-East",
    },
    {
        "name": "Lê Hoàng Cường",
        "company": "Cty Minh Long",
        "vehicle": "Honda Civic 2025",
        "vin": "2HKRS4H7XPH008910",
        "region": "US-Central",
    },
    {
        "name": "Phạm Thu Dung",
        "company": "Khách cá nhân",
        "vehicle": "Honda Pilot 2024",
        "vin": "5FNYF6H5XMB011213",
        "region": "EU-West",
    },
]


def mock_customer(idx: int) -> dict[str, str]:
    """Chọn hồ sơ khách giả ổn định theo số thứ tự ticket (deterministic)."""
    return MOCK_CUSTOMERS[idx % len(MOCK_CUSTOMERS)]


def load_tickets() -> list[dict[str, Any]]:
    """Đọc toàn bộ ticket từ cases.jsonl (mỗi dòng 1 ticket)."""
    if not CASE_LOG.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in CASE_LOG.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def save_tickets(rows: list[dict[str, Any]]) -> None:
    """Ghi đè toàn bộ ticket (dùng khi cập nhật trạng thái/override)."""
    CASE_LOG.parent.mkdir(parents=True, exist_ok=True)
    with CASE_LOG.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def update_ticket(ticket_id: str, **changes: Any) -> dict[str, Any] | None:
    """Cập nhật 1 ticket theo id rồi lưu lại file. Trả về bản ghi mới (hoặc None)."""
    rows = load_tickets()
    updated: dict[str, Any] | None = None
    for r in rows:
        if r.get("ticket_id") == ticket_id:
            r.update(changes)
            updated = r
            break
    if updated is not None:
        save_tickets(rows)
    return updated


def get_ticket(ticket_id: str) -> dict[str, Any] | None:
    """Lấy 1 ticket theo id."""
    return next((r for r in load_tickets() if r.get("ticket_id") == ticket_id), None)


def log_case(result: dict[str, Any]) -> str:
    """Tạo 1 ticket phiếu lỗi từ ca chẩn đoán, ghi vào cases.jsonl. Trả về ticket_id."""
    res = result.get("res") or {}
    diag = res.get("diagnosis", {})
    arts = res.get("artifacts", {}) or {}
    rag = result.get("rag") or {}
    existing = load_tickets()
    n = len(existing) + 1
    row: dict[str, Any] = {
        "ticket_id": f"HG-{n:04d}",
        "ts": datetime.now(UTC).isoformat(),
        "status": "pending",  # pending | done
        "override_rc": None,  # RC nhân viên ghi đè (nếu model sai)
        "mode": "DEMO" if result.get("demo") else "SLM",
        "base": BASE,
        "adapter": ADAPTER,
        "customer": mock_customer(n - 1),
        "complaint": result.get("complaint"),
        "think": result.get("think"),
        "root_cause": diag.get("leading_root_cause"),
        "confidence": diag.get("confidence"),
        "sub_cause": result.get("sub_cause"),  # MOCK (model xuất sau khi train lại)
        "difficulty": result.get("difficulty"),  # easy | hard | abstain
        "origin": result.get("origin", "direct"),  # direct (TH2) | escalated (TH3)
        "runbook_id": res.get("runbook_id"),
        "owner_team": res.get("owner_team"),
        "support_contact": res.get("support_contact"),
        "differential": diag.get("differential", []),
        "evidence_in_ticket": diag.get("evidence_in_ticket", []),
        "to_confirm": diag.get("to_confirm", []),
        "customer_email": arts.get("customer_email"),
        "diagram_mermaid": arts.get("diagram_mermaid"),
        "parsed_ok": result.get("res") is not None,
        "rag_root_cause": rag.get("leading_root_cause"),
        "rag_similarity": rag.get("similarity"),
        "latency_s": round(result.get("latency", 0.0), 3),
        "new_tokens": result.get("new_tokens", 0),
        "tokens_per_s": (
            round(tps, 1) if (tps := result.get("tokens_per_s")) is not None else None
        ),
        "raw_output": result.get("text"),
    }
    existing.append(row)
    save_tickets(existing)
    log.info("logged ticket %s (rc=%s)", row["ticket_id"], row["root_cause"])
    return row["ticket_id"]
