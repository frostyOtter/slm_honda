"""Streamlit demo cho Honda Entitlement Resolver (PoC §8) — multipage: /customer · /services.

Chạy:  uv run streamlit run app.py   (mở /customer hoặc /services)

Leo thang 2 giai đoạn (PP4, xem docs/escalation-methods.md):
  • /customer — chat hỗ trợ khách. Phân loại KHÓ/DỄ theo sub_cause:
      - DỄ  → GĐ1 trả phiếu khách (lỗi + bước nhanh) + nút "Chưa được".
              khách OK → dừng (TH1) · bấm "Chưa được" → tạo phiếu nội bộ (TH3).
      - KHÓ/abstain → tạo phiếu nội bộ ngay (TH2).
  • /services — hàng đợi phiếu lỗi cho nhân viên (thông tin khách, chẩn đoán,
    bộ phận chịu trách nhiệm, email khách, sơ đồ mermaid + nút xử lý).

LƯU Ý (mock): adapter hiện tại CHƯA xuất sub_cause/difficulty — hai trường này đang
được BỊA (SUBCAUSE_DIFFICULTY + mock_subcause) để dựng giao diện; train lại theo PP4
để model tự xuất. Mỗi phiếu nội bộ ghi 1 dòng outputs/demo/cases.jsonl.

Env (không hardcode path máy cá nhân):
    HONDA_BASE      base model (mặc định Qwen/Qwen3.5-9B)
    HONDA_ADAPTER   thư mục adapter SFT/DPO (mặc định checkpoints/sft/best)
    HONDA_4BIT      nạp base 4-bit? "true"=QLoRA (mặc định true)
Nếu KHÔNG nạp được model (thiếu GPU/adapter) → chạy DEMO mode từ ground truth (vẫn trung thực).
"""

from __future__ import annotations

import html
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from slm_coach.datagen.core import answer_for_complaint, assistant_content
from slm_coach.eval.rag import RagBaseline
from slm_coach.ground_truth import SYSTEM_PROMPT
from slm_coach.oracle import parse_output

BASE = os.environ.get("HONDA_BASE", "Qwen/Qwen3.5-9B")
ADAPTER = os.environ.get("HONDA_ADAPTER", "checkpoints/sft/best")
FOUR_BIT = os.environ.get("HONDA_4BIT", "true").strip().lower() not in ("false", "0", "no")
MAX_NEW_TOKENS = int(os.environ.get("HONDA_MAX_NEW_TOKENS", "640"))
CASE_LOG = Path(os.environ.get("HONDA_CASE_LOG", "outputs/demo/cases.jsonl"))

#: Nhãn thân thiện cho khách (Tab 1) — tên RC kỹ thuật → mô tả dễ hiểu.
RC_LABEL = {
    "TCU_OFFLINE": "Xe đang mất kết nối (TCU offline)",
    "ENTITLEMENT_CACHE_STALE": "Ứng dụng hiển thị cũ (cache chưa cập nhật)",
    "ELIGIBILITY_RULE_CONFLICT": "Xung đột điều kiện gói/khu vực (eligibility)",
    "INSUFFICIENT_EVIDENCE": "Chưa đủ thông tin để kết luận",
}

SAMPLES = {
    "TCU offline": (
        "I bought Remote Start 3 days ago and it still won't work. My car has been parked in my "
        "building's underground garage all week. When I tap remote start in the app it just spins "
        "and then times out. The subscription itself shows active though."
    ),
    "Cache stale": (
        "I subscribed to Remote Climate a couple of days ago. I can see it active on the website "
        "but the app shows it as off. It worked fine yesterday and then suddenly stopped — it's "
        "intermittent, logging out and back in sometimes helps."
    ),
    "Eligibility": (
        "I paid for the Touring package yesterday but the app keeps prompting me to Subscribe even "
        "though I already paid. I have a CR-V Touring here in US-West."
    ),
    "Ambiguous (abstain)": "It just doesn't work. I paid for it and nothing happens.",
}

# ---------------------------------------------------------------------------
# MOCK phân loại KHÓ/DỄ (PP4). Adapter hiện tại CHƯA xuất sub_cause/difficulty —
# ở đây bịa để dựng giao diện; sau khi train lại (doc escalation-methods §1b) model
# sẽ tự xuất và ta chỉ việc đọc `diagnosis.sub_cause`/`difficulty`.
# ---------------------------------------------------------------------------
SUBCAUSE_DIFFICULTY = {
    "TCU_OFFLINE": {
        "easy": [
            "no_signal_garage",
            "weak_signal_remote",
            "tcu_asleep",
            "tcu_firmware_hang",
            "low_12v_battery",
            "carrier_outage",
        ],
        "hard": ["tcu_hardware_fault"],
    },
    "ENTITLEMENT_CACHE_STALE": {
        "easy": [
            "app_client_cache",
            "multi_device_sync_lag",
            "ccs_server_cache_ttl",
            "cdn_edge_cache",
            "invalidation_missed",
        ],
        "hard": [],
    },
    "ELIGIBILITY_RULE_CONFLICT": {
        "easy": [],
        "hard": [
            "region_not_in_matrix",
            "trim_not_in_matrix",
            "plan_tier_not_enabled",
            "matrix_stale_new_model_year",
            "rule_misconfig_bug",
            "promo_bundle_edge",
        ],
    },
}

#: Cue → sub_cause (mock đoán để demo; model sẽ xuất thật sau khi train lại).
_SUBCAUSE_CUES = [
    ("TCU_OFFLINE", "no_signal_garage", ["garage", "underground", "basement", "no signal"]),
    ("TCU_OFFLINE", "weak_signal_remote", ["rural", "weak signal", "remote area", "countryside"]),
    ("TCU_OFFLINE", "tcu_asleep", ["hasn't been driven", "sitting", "for weeks", "not driven"]),
    ("TCU_OFFLINE", "low_12v_battery", ["battery", "12v", "dead battery"]),
    (
        "ENTITLEMENT_CACHE_STALE",
        "app_client_cache",
        ["website but the app", "app shows", "reinstall", "log out", "sign out"],
    ),
    (
        "ENTITLEMENT_CACHE_STALE",
        "multi_device_sync_lag",
        ["another phone", "two devices", "other device"],
    ),
    (
        "ELIGIBILITY_RULE_CONFLICT",
        "region_not_in_matrix",
        ["region", "us-west", "us-east", "europe"],
    ),
    ("ELIGIBILITY_RULE_CONFLICT", "trim_not_in_matrix", ["touring", "trim", "ex-l", "sport"]),
]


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


@st.cache_resource
def load_model() -> tuple[object, object] | None:
    """Nạp base + adapter; trả None nếu thiếu GPU/torch/adapter (→ DEMO mode từ ground truth)."""
    try:
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        # TF32 cho matmul → nhanh hơn, không ảnh hưởng chất lượng ở mức demo.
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
            # Gộp LoRA vào base khi chạy bf16 → bỏ dispatch per-layer của PEFT lúc decode
            # (~1.85x nhanh hơn, ~38 tok/s thay vì ~21). QLoRA 4-bit không merge được nên bỏ qua.
            if not FOUR_BIT:
                model = model.merge_and_unload().eval()
        else:
            model, tok = base.eval(), AutoTokenizer.from_pretrained(BASE)
        return model, tok
    except Exception as exc:  # noqa: BLE001 - any failure → DEMO mode
        st.warning(f"Model not loaded ({type(exc).__name__}); running DEMO mode from ground truth.")
        return None


def generate(complaint: str, loaded: tuple[object, object] | None) -> tuple[str, float]:
    """Return (assistant_text, latency_s). Uses the model if loaded, else the ground-truth demo."""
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
    with torch.no_grad():
        out = model.generate(
            **enc,
            max_new_tokens=MAX_NEW_TOKENS,
            do_sample=False,
            pad_token_id=tok.pad_token_id or tok.eos_token_id,
        )
    text = tok.decode(out[0][enc["input_ids"].shape[1] :], skip_special_tokens=True).strip()
    return text, time.perf_counter() - t0


def render_customer_card(res: dict) -> None:
    """Phiếu KHÁCH (GĐ1): lỗi dự đoán + các bước xử lý nhanh. Không confidence/differential."""
    diag = res.get("diagnosis", {})
    lead = diag.get("leading_root_cause", "?")
    label = RC_LABEL.get(lead, lead)
    st.markdown(f"**🔧 Vấn đề của bạn: {label}**")
    st.markdown(res.get("why_plain", "—"))
    eta = res.get("eta_ttr")
    if eta:
        st.caption(f"⏱️ Dự kiến khắc phục: {eta}")

    css = res.get("customer_self_service") or []
    if css:
        st.markdown("**✅ Các bước bạn thử nhé:**")
        for s in css:
            st.markdown(
                f"- **Bước {s.get('tier', '?')}** "
                f"({s.get('expected_time', '')}): {s.get('action', '')}"
            )


#: Trạng thái ticket → nhãn hiển thị.
_STATUS = {"pending": "🟡 Chờ xử lý", "done": "🟢 Hoàn thành"}

#: Mock khách hàng (dữ liệu GIẢ cho demo — model closed-book không có thông tin khách thật).
MOCK_CUSTOMERS = [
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


def _mock_customer(idx: int) -> dict:
    """Chọn hồ sơ khách giả ổn định theo số thứ tự ticket (deterministic)."""
    return MOCK_CUSTOMERS[idx % len(MOCK_CUSTOMERS)]


def load_tickets() -> list[dict]:
    """Đọc toàn bộ ticket từ cases.jsonl (mỗi dòng 1 ticket)."""
    if not CASE_LOG.exists():
        return []
    rows = []
    for line in CASE_LOG.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def save_tickets(rows: list[dict]) -> None:
    """Ghi đè toàn bộ ticket (dùng khi cập nhật trạng thái/override)."""
    try:
        CASE_LOG.parent.mkdir(parents=True, exist_ok=True)
        with CASE_LOG.open("w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    except OSError as exc:  # noqa: BLE001 - lỗi ghi không được làm hỏng demo
        st.warning(f"Không ghi được ticket log ({type(exc).__name__}: {exc}).")


def update_ticket(ticket_id: str, **changes) -> None:
    """Cập nhật 1 ticket theo id rồi lưu lại file."""
    rows = load_tickets()
    for r in rows:
        if r.get("ticket_id") == ticket_id:
            r.update(changes)
            break
    save_tickets(rows)


def log_case(result: dict) -> str:
    """Tạo 1 ticket phiếu lỗi từ ca chẩn đoán, ghi vào cases.jsonl. Trả về ticket_id."""
    res = result["res"] or {}
    diag = res.get("diagnosis", {})
    arts = res.get("artifacts", {}) or {}
    rag = result["rag"]
    existing = load_tickets()
    n = len(existing) + 1
    row = {
        "ticket_id": f"HG-{n:04d}",
        "ts": datetime.now(UTC).isoformat(),
        "status": "pending",  # pending | done
        "override_rc": None,  # RC nhân viên ghi đè (nếu model sai)
        "mode": "DEMO" if result["demo"] else "SLM",
        "base": BASE,
        "adapter": ADAPTER,
        "customer": _mock_customer(n - 1),
        "complaint": result["complaint"],
        "think": result["think"],
        "root_cause": diag.get("leading_root_cause"),
        "confidence": diag.get("confidence"),
        "sub_cause": result.get("sub_cause"),  # MOCK (model xuất sau khi train lại)
        "difficulty": result.get("difficulty"),  # easy | hard | abstain
        "origin": result.get("origin", "direct"),  # direct (TH2) | escalated (TH3)
        "runbook_id": res.get("runbook_id"),
        "owner_team": res.get("owner_team"),  # bộ phận chịu trách nhiệm xác nhận lỗi
        "support_contact": res.get("support_contact"),
        "differential": diag.get("differential", []),
        "evidence_in_ticket": diag.get("evidence_in_ticket", []),
        "to_confirm": diag.get("to_confirm", []),
        "customer_email": arts.get("customer_email"),
        "diagram_mermaid": arts.get("diagram_mermaid"),
        "parsed_ok": result["res"] is not None,
        "rag_root_cause": rag.get("leading_root_cause"),
        "rag_similarity": rag.get("similarity"),
        "latency_s": round(result["latency"], 3),
        "raw_output": result["text"],
    }
    existing.append(row)
    save_tickets(existing)
    return row["ticket_id"]


def render_mermaid(code: str, height: int = 380) -> None:
    """Vẽ sơ đồ mermaid thật (nhúng mermaid.js từ CDN, set qua textContent để chống injection)."""
    payload = json.dumps(code or "")
    doc = f"""
    <div id="mmd" class="mermaid" style="text-align:center;font-family:sans-serif"></div>
    <script type="module">
      import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs';
      const el = document.getElementById('mmd');
      el.textContent = {payload};
      mermaid.initialize({{ startOnLoad: false, securityLevel: 'loose' }});
      try {{ await mermaid.run({{ nodes: [el] }}); }}
      catch (e) {{ el.innerHTML = '<pre style="color:#b00">' + (e?.message || e) + '</pre>'; }}
    </script>
    """
    components.html(doc, height=height, scrolling=True)


def render_internal_queue() -> None:
    """Tab NỘI BỘ = hàng đợi phiếu lỗi (trái: danh sách ticket · phải: chi tiết)."""
    tickets = load_tickets()
    if not tickets:
        st.info(
            "Chưa có phiếu lỗi nào. Ticket được tạo từ tab **Khách hàng** khi ca **khó** "
            "(chuyển nội bộ ngay) hoặc khi khách bấm **“Chưa được”** (leo thang)."
        )
        return
    tickets = list(reversed(tickets))  # mới nhất lên đầu
    sel_id = st.session_state.get("sel_ticket")  # None khi vừa vào → chưa hiện phiếu nào

    left, right = st.columns([1, 2], gap="medium")
    with left:
        st.markdown("**📥 Hàng đợi phiếu lỗi**")
        for t in tickets:
            cust = t.get("customer") or {}
            name = html.escape(cust.get("name") or "Khách Zalo")
            rc = t.get("override_rc") or t.get("root_cause") or "?"
            tag = html.escape(f"{rc} · {t.get('runbook_id') or '—'}")
            is_sel = t["ticket_id"] == sel_id
            status = _STATUS.get(t.get("status", "pending"), t.get("status", "—"))
            ts = t.get("ts", "") or ""
            when = f"{ts[8:10]}/{ts[5:7]} {ts[11:16]}" if len(ts) >= 16 else ts
            msg = html.escape((t.get("complaint", "") or "").strip())
            with st.container(border=True):  # mỗi ticket = 1 thẻ tin nhắn (kiểu Zalo)
                # đầu thẻ: tên khách + thời gian
                st.markdown(
                    "<div style='display:flex;justify-content:space-between;align-items:center'>"
                    f"<span style='font-weight:600'>💬 {name}</span>"
                    f"<span style='color:#98a2b3;font-size:.78rem'>{when}</span></div>",
                    unsafe_allow_html=True,
                )
                # bong bóng nội dung khiếu nại
                st.markdown(
                    "<div style='background:#eef4ff;border-radius:10px;padding:8px 12px;"
                    f"margin:6px 0;font-size:.88rem;line-height:1.4;color:#1d2939'>{msg}</div>",
                    unsafe_allow_html=True,
                )
                # chip trạng thái + RC/runbook
                st.markdown(
                    "<div style='display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px'>"
                    "<span style='background:#eaf0ff;color:#2f6fed;border-radius:6px;"
                    f"padding:2px 8px;font-size:.72rem;font-weight:600'>{status}</span>"
                    "<span style='background:#f2f4f7;color:#475467;border-radius:6px;"
                    f"padding:2px 8px;font-size:.72rem'>{tag}</span></div>",
                    unsafe_allow_html=True,
                )
                # nút chọn phiếu
                if st.button(
                    "✓ Đang xem" if is_sel else "Xem phiếu →",
                    key=f"tk_{t['ticket_id']}",
                    use_container_width=True,
                    type="primary" if is_sel else "secondary",
                ):
                    st.session_state["sel_ticket"] = t["ticket_id"]

    ticket = next((t for t in tickets if t["ticket_id"] == sel_id), None)
    with right:
        if ticket is None:
            st.info("👈 Chọn một phiếu lỗi trong hàng đợi để xem chi tiết.")
        else:
            _render_ticket_detail(ticket)


def _render_ticket_detail(t: dict) -> None:
    """Phiếu lỗi bên phải: thông tin khách, ticket, chẩn đoán, to_confirm, email, mermaid, nút."""
    cust = t.get("customer") or {}
    rc = t.get("root_cause") or "?"
    eff_rc = t.get("override_rc") or rc
    status = _STATUS.get(t.get("status", "pending"), "")
    st.markdown(f"### 🎫 Phiếu lỗi {t['ticket_id']} — {status}")

    # --- Khối: Thông tin khách ---
    with st.container(border=True):
        st.markdown("**👤 Thông tin khách** _(dữ liệu mock cho demo)_")
        c = st.columns(2)
        c[0].markdown(
            f"- **Tên:** {cust.get('name', '—')}\n"
            f"- **Công ty:** {cust.get('company', '—')}\n"
            f"- **Khu vực:** {cust.get('region', '—')}"
        )
        c[1].markdown(
            f"- **Xe:** {cust.get('vehicle', '—')}\n"
            f"- **VIN:** `{cust.get('vin', '—')}`\n"
            f"- **Thời gian:** {t.get('ts', '')[:16]}"
        )

    # --- Khối: Ticket khiếu nại ---
    with st.container(border=True):
        st.markdown("**📩 Ticket khiếu nại**")
        st.info(t.get("complaint", "—"))

    # --- Khối: Chẩn đoán AI + prediction ---
    with st.container(border=True):
        st.markdown(f"**🧠 Chẩn đoán của AI → {eff_rc}  ·  confidence {t.get('confidence')}**")
        if t.get("override_rc"):
            st.caption(f"✏️ Nhân viên đã ghi đè: {rc} → {t['override_rc']}")
        if t.get("think"):
            st.info(t["think"])
        st.markdown("**Prediction của model (differential)**")
        for d in t.get("differential", []) or []:
            st.markdown(f"- `{d.get('rc')}` ({d.get('likelihood')}): {d.get('why')}")

    # --- Khối: Bộ phận chịu trách nhiệm xác nhận + to_confirm ---
    with st.container(border=True):
        st.markdown(f"**🏢 Bộ phận chịu trách nhiệm xác nhận lỗi: {t.get('owner_team') or '—'}**")
        if t.get("support_contact"):
            st.caption(f"Liên hệ: {t['support_contact']}")
        st.markdown("Cần xác thực các mục dưới trước khi đóng ticket:")
        for cf in t.get("to_confirm", []) or ["—"]:
            st.markdown(f"- ☐ {cf}")

    # --- Khối: Email cho khách ---
    with st.container(border=True):
        st.markdown("**📧 Email cho khách** _(bấm icon copy góc phải để gửi)_")
        st.code(t.get("customer_email") or "—", language="markdown")

    # --- Khối: Metadata (latency) ---
    with st.container(border=True):
        st.caption(f"⚡ {t.get('latency_s', '—')}s · mode {t.get('mode', '—')} · closed-book")

    # --- Khối: Nút hành động ---
    with st.container(border=True):
        _render_ticket_actions(t)


def _render_ticket_actions(t: dict) -> None:
    """Hàng nút hành động của phiếu lỗi: Đánh dấu hoàn thành · Sửa/ghi đè RC."""
    tid = t["ticket_id"]
    cols = st.columns(2)
    if cols[0].button("✔️ Đánh dấu hoàn thành", key=f"dn_{tid}", use_container_width=True):
        update_ticket(tid, status="done")
        st.rerun()
    with cols[1].popover("✏️ Sửa / ghi đè RC", use_container_width=True):
        new_rc = st.selectbox("Chọn RC đúng:", list(RC_LABEL), key=f"ov_sel_{tid}")
        if st.button("Lưu RC", key=f"ov_save_{tid}"):
            update_ticket(tid, override_rc=new_rc)
            st.rerun()

    if t.get("override_rc"):
        st.caption(f"✏️ Ghi đè → {t['override_rc']}")


def _diagnose(complaint: str) -> dict:
    """Chạy model 1 lần → dựng result + mock sub_cause/difficulty (dùng chung cho mọi TH)."""
    loaded = load_model()
    with st.spinner("Đang chẩn đoán… (SLM ~35s/câu; DEMO tức thì)"):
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
        "rag": RagBaseline().predict(complaint),
        "latency": latency,
        "demo": loaded is None,
        "sub_cause": sub_cause,
        "difficulty": difficulty,
    }


def _handle_complaint(complaint: str) -> None:
    """Luồng PP4 (doc §1): phân loại → GĐ1 khách (dễ) hoặc chuyển nội bộ ngay (khó/abstain)."""
    chat = st.session_state.setdefault("cust_chat", [])
    result = _diagnose(complaint)

    if result["res"] is None:  # model trả output không parse được
        chat.append(
            {
                "role": "assistant",
                "kind": "text",
                "text": "Xin lỗi, hệ thống chưa đọc được yêu cầu. "
                "Chúng tôi sẽ chuyển nhân viên hỗ trợ.",
            }
        )
        result["origin"] = "direct"
        tid = log_case(result)
        chat.append({"role": "assistant", "kind": "handoff", "ticket_id": tid})
        return

    diff = result["difficulty"]
    if diff == "easy":  # GĐ1: trả khách + chờ phản hồi (TH1/TH3)
        chat.append({"role": "assistant", "kind": "card", "res": result["res"]})
        st.session_state["cust_active"] = result  # ca đang chờ khách phản hồi
    else:  # khó/abstain → chuyển nội bộ ngay (TH2)
        result["origin"] = "direct"
        tid = log_case(result)
        msg = (
            "Cảm ơn bạn. Trường hợp này cần đội kỹ thuật kiểm tra phía hệ thống, "
            "chúng tôi đã tạo phiếu và chuyển nhân viên hỗ trợ."
        )
        chat.append({"role": "assistant", "kind": "text", "text": msg})
        chat.append({"role": "assistant", "kind": "handoff", "ticket_id": tid})


def _resolve_ok() -> None:
    """TH1: khách báo đã xử lý được → cảm ơn, KHÔNG tạo phiếu nội bộ."""
    chat = st.session_state.setdefault("cust_chat", [])
    chat.append(
        {
            "role": "assistant",
            "kind": "text",
            "text": "Tuyệt vời! Rất vui vì vấn đề đã được giải quyết. 🎉",
        }
    )
    st.session_state["cust_active"] = None


def _escalate() -> None:
    """TH3: khách bấm 'Chưa được' → GĐ2 tạo phiếu nội bộ (leo thang)."""
    chat = st.session_state.setdefault("cust_chat", [])
    result = st.session_state.get("cust_active")
    if result:
        result["origin"] = "escalated"
        tid = log_case(result)  # GĐ2 (mock từ cùng lõi; sau train PP4 sẽ là gen lượt 2 thật)
        chat.append({"role": "assistant", "kind": "handoff", "ticket_id": tid})
    st.session_state["cust_active"] = None


#: Câu chào trợ lý gửi khi khách bấm "Bắt đầu".
GREETING = (
    "Xin chào 👋 Tôi là **trợ lý hỗ trợ Honda**, chuyên xử lý các vấn đề về "
    "gói dịch vụ, kết nối và quyền lợi trên Honda Pay/App. "
    "Bạn cho tôi biết vấn đề mình đang gặp nhé!"
)


def page_customer() -> None:
    """Trang KHÁCH HÀNG (/customer) — chat như hỗ trợ Zalo (PP4)."""
    hdr, rst = st.columns([0.78, 0.22], vertical_alignment="center")
    with hdr:
        st.title("💬 Hỗ trợ khách hàng Honda")
        st.caption("Nhập vấn đề bạn gặp phải — trợ lý sẽ gợi ý cách xử lý nhanh.")
    # nút reset ở góc trên bên phải (chỉ khi đã bắt đầu hội thoại)
    if st.session_state.get("cust_started"):
        with rst:
            if st.button("🗑️ Hội thoại mới", use_container_width=True):
                st.session_state["cust_chat"] = [
                    {"role": "assistant", "kind": "text", "text": GREETING}
                ]
                st.session_state["cust_active"] = None
                st.rerun()

    # Màn hình chào: chưa bắt đầu → chỉ hiện nút "Bắt đầu"
    if not st.session_state.get("cust_started"):
        st.info("Nhấn **Bắt đầu** để trò chuyện với trợ lý hỗ trợ Honda.")
        if st.button("▶️ Bắt đầu", type="primary", use_container_width=True):
            st.session_state["cust_started"] = True
            st.session_state["cust_chat"] = [
                {"role": "assistant", "kind": "text", "text": GREETING}
            ]
            st.session_state["cust_active"] = None
            st.rerun()
        return

    chat = st.session_state.setdefault("cust_chat", [])
    for m in chat:
        avatar = "🧑" if m["role"] == "user" else "🤖"
        with st.chat_message(m["role"], avatar=avatar):
            kind = m.get("kind")
            if m["role"] == "user":
                st.markdown(m["text"])
            elif kind == "card":
                render_customer_card(m["res"])
            elif kind == "handoff":
                st.markdown(
                    f"✅ Đã tạo phiếu **{m['ticket_id']}** và chuyển nhân viên hỗ trợ. "
                    "Bạn vui lòng đợi trong ít phút ạ."
                )
            else:
                st.markdown(m.get("text", ""))

    # có câu vừa gửi đang chờ chẩn đoán → chạy model ở đây (spinner hiện NGAY dưới câu khách)
    pending = st.session_state.pop("pending_complaint", None)
    if pending is not None:
        _handle_complaint(pending)
        st.rerun()

    # ca dễ đang chờ phản hồi khách → 2 nút TH1 / TH3
    if st.session_state.get("cust_active"):
        st.divider()
        st.markdown("**Các bước trên có giúp được bạn không?**")
        c1, c2 = st.columns(2)
        if c1.button("✅ Đã xử lý được", use_container_width=True):
            _resolve_ok()
            st.rerun()
        if c2.button("❌ Chưa được — cần nhân viên", use_container_width=True):
            _escalate()
            st.rerun()

    if prompt := st.chat_input("Nhập vấn đề của bạn…"):
        chat.append({"role": "user", "text": prompt})  # hiện câu khách ngay
        st.session_state["pending_complaint"] = prompt  # chẩn đoán ở lần rerun sau
        st.rerun()


def page_services() -> None:
    """Trang NỘI BỘ (/services) — hàng đợi phiếu lỗi cho nhân viên."""
    mode = "DEMO (ground truth)" if load_model() is None else f"SLM ({Path(ADAPTER).name})"
    st.title("🔒 Honda Resolver — Nội bộ")
    st.caption(
        f"Hàng đợi phiếu lỗi (tạo từ tab Khách hàng).  ·  Mode: **{mode}**  ·  Base: `{BASE}`"
    )
    render_internal_queue()


st.set_page_config(page_title="Honda Entitlement Resolver", page_icon="🚗", layout="wide")

#: Hiệu ứng trỏ chuột / nhấp chuột cho các khối bo viền và nút bấm.
st.markdown(
    """
    <style>
    /* Khối bo viền (st.container(border=True)) — nâng nhẹ + đổ bóng khi rê chuột */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 12px;
        transition: box-shadow .18s ease, transform .18s ease, border-color .18s ease;
    }
    div[data-testid="stVerticalBlockBorderWrapper"]:hover {
        border-color: #2f6fed !important;
        box-shadow: 0 6px 18px rgba(47,111,237,.18);
        transform: translateY(-2px);
    }
    div[data-testid="stVerticalBlockBorderWrapper"]:active {
        transform: translateY(0) scale(.997);
        box-shadow: 0 2px 8px rgba(47,111,237,.14);
    }
    /* Nút bấm — nhích lên khi hover, lún xuống khi nhấp */
    .stButton > button {
        transition: transform .12s ease, box-shadow .12s ease, filter .12s ease;
    }
    .stButton > button:hover {
        transform: translateY(-1px);
        box-shadow: 0 4px 12px rgba(0,0,0,.14);
        filter: brightness(1.03);
    }
    .stButton > button:active {
        transform: translateY(0) scale(.96);
        box-shadow: 0 1px 4px rgba(0,0,0,.12);
    }
    </style>
    """,
    unsafe_allow_html=True,
)

_nav = st.navigation(
    [
        st.Page(page_customer, title="Khách hàng", icon="💬", url_path="customer", default=True),
        st.Page(page_services, title="Nội bộ", icon="🔒", url_path="services"),
    ]
)
_nav.run()
