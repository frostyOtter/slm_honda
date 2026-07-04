"""Test API demo qua TestClient (DEMO mode, kho phiếu tạm)."""

from __future__ import annotations

import pytest

# 4 kịch bản closed-book (khớp demo_script.txt).
TCU = (
    "I bought Remote Start 3 days ago and it still won't work. My car has been parked in my "
    "building's underground garage all week. When I tap remote start in the app it just spins "
    "and then times out. The subscription itself shows active though."
)
CACHE = (
    "I subscribed to Remote Climate a couple of days ago. I can see it active on the website "
    "but the app shows it as off. It worked fine yesterday and then suddenly stopped — it's "
    "intermittent, logging out and back in sometimes helps."
)
ELIG = (
    "I paid for the Touring package yesterday but the app keeps prompting me to Subscribe even "
    "though I already paid. I have a CR-V Touring here in US-West."
)
AMBIG = "It just doesn't work. I paid for it and nothing happens."


def test_config_demo_mode(client):
    r = client.get("/api/config")
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "DEMO"
    assert body["base"] and body["greeting"]


@pytest.mark.parametrize("complaint", [TCU, CACHE])
def test_easy_cases_return_card(client, complaint):
    r = client.post("/api/diagnose", json={"complaint": complaint})
    assert r.status_code == 200
    body = r.json()
    assert body["outcome"] == "card"
    assert body["diagnosis_id"]
    card = body["card"]
    assert card["rc_label"] and card["why_plain"]
    assert len(card["steps"]) >= 1  # có bước tự xử lý


@pytest.mark.parametrize("complaint", [ELIG, AMBIG])
def test_hard_and_abstain_create_ticket(client, complaint):
    r = client.post("/api/diagnose", json={"complaint": complaint})
    assert r.status_code == 200
    body = r.json()
    assert body["outcome"] == "handoff"
    assert body["ticket_id"]
    # phiếu đã nằm trong hàng đợi
    q = client.get("/api/tickets").json()
    assert any(t["ticket_id"] == body["ticket_id"] for t in q)


def test_escalation_flow(client):
    """Ca DỄ → card → khách bấm 'chưa được' → tạo phiếu leo thang."""
    diag = client.post("/api/diagnose", json={"complaint": TCU}).json()
    assert diag["outcome"] == "card"
    did = diag["diagnosis_id"]
    r = client.post("/api/tickets", json={"diagnosis_id": did, "origin": "escalated"})
    assert r.status_code == 200
    tid = r.json()["ticket_id"]
    detail = client.get(f"/api/tickets/{tid}").json()
    assert detail["origin"] == "escalated"
    assert detail["root_cause"] == "TCU_OFFLINE"
    # diagnosis_id đã dùng 1 lần → gọi lại 404
    assert client.post("/api/tickets", json={"diagnosis_id": did}).status_code == 404


def test_ticket_patch_status_and_override(client):
    tid = client.post("/api/diagnose", json={"complaint": ELIG}).json()["ticket_id"]
    r = client.patch(f"/api/tickets/{tid}", json={"status": "done"})
    assert r.status_code == 200 and r.json()["status"] == "done"
    r2 = client.patch(f"/api/tickets/{tid}", json={"override_rc": "TCU_OFFLINE"})
    assert r2.json()["override_rc"] == "TCU_OFFLINE"


def test_empty_complaint_422(client):
    assert client.post("/api/diagnose", json={"complaint": "   "}).status_code == 422


def test_unknown_ticket_404(client):
    assert client.get("/api/tickets/HG-9999").status_code == 404
