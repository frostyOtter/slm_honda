# Leo thang 2 giai đoạn (1-of-2): các phương pháp đề xuất

> **Lưu ý (cập nhật):** demo đã chuyển từ Streamlit (`app.py`, đã xóa) sang **Next.js + FastAPI**
> trong `demo_web/`. Các tham chiếu `app.py`/`coach_app.py`/`st.session_state` dưới đây là **thiết kế
> lịch sử**; cài đặt tương ứng nay nằm ở `demo_web/backend/` (luồng PP4: `diagnosis.py` + routes trong
> `app.py`) và `demo_web/frontend/app/customer/page.tsx` (lịch sử hội thoại giữ ở React state).

## 3 trường hợp cần xử lý

Hai trục quyết định: **phân loại** (từ `sub_cause`, lúc chẩn đoán) = dễ/khó; **phản hồi khách**
(lúc runtime, chỉ áp cho nhánh dễ) = chịu / không chịu.

| TH | Đường đi | Kết thúc ở |
|---|---|---|
| **TH1** | `sub_cause` **dễ** → trả **khách** → khách **chịu** | Khách (không sinh nội bộ) |
| **TH2** | `sub_cause` **khó** → trả **nội bộ** ngay | Nội bộ |
| **TH3** | `sub_cause` **dễ** → trả **khách** → khách **không chịu (No)** → trả **nội bộ** | Nội bộ (leo thang) |

> TH1 và TH3 **xuất phát giống hệt** (dễ → khách); chỉ khác ở việc khách có bấm "Chưa được" hay không.
> Vì thế `sub_cause` không phân biệt TH1 vs TH3 — chỉ phản hồi khách lúc runtime mới phân biệt.

```
[Diagnose] → phân loại theo sub_cause
   │
   ├─ KHÓ ───────────────────────────────→ NỘI BỘ                 ← TH2 (kết thúc)
   │
   └─ DỄ → GĐ1: render bước cho KHÁCH
              ├─ khách OK ────────────────→ dừng                  ← TH1 (kết thúc)
              └─ bấm "Chưa được" → GĐ2: sinh + render NỘI BỘ      ← TH3 (leo thang)
```

Bốn phương pháp chỉ khác nhau ở **cách sinh nội dung mỗi giai đoạn**; cả 4 đều xử lý đủ 3 TH
(TH2 = nhánh khó; TH1 = nhánh dễ không bấm nút; TH3 = nhánh dễ + bấm nút → GĐ2).

---

## 1b. Phân loại sub_cause: dễ / khó (bảng tường minh)

Độ khó **không suy được tin cậy từ text** (`fix_steps`/`escalate_note`) — ví dụ `webhook_delayed`,
`token_expired` là dễ nhưng câu chữ không có "Ask the customer". Vì thế dùng **khóa `sub_cause` →
tra bảng cố định** dưới đây (tất định, khớp `diagnosis.sub_cause` có sẵn trong mỗi record).

**Nguyên tắc phân biệt:**
- **easy** = có hành động **khách tự làm được** đáng hiển thị ở GĐ1 (di chuyển xe, đánh thức TCU, sạc
  ắc-quy, reinstall/đăng nhập lại, cập nhật app, đăng nhập đúng account, chờ tự settle). Kể cả khi
  ladder có thể thất bại → đó chính là TH3 (leo thang sang nội bộ).
- **hard** = chỉ **nội bộ/kỹ sư** xử lý được, khách không thao tác gì có ích (sửa matrix/rule/mapping
  ở server, deploy code, replay event bị drop, dedup/refund charge, RMA phần cứng) → ra nội bộ ngay.

| Root cause | easy → 2 lượt (khách → No → nội bộ) | hard → 1 lượt (nội bộ ngay) |
|---|---|---|
| **TCU_OFFLINE** | `no_signal_garage`, `weak_signal_remote`, `tcu_asleep`, `tcu_firmware_hang`, `low_12v_battery`, `carrier_outage` | `tcu_hardware_fault` |
| **ENTITLEMENT_CACHE_STALE** | `app_client_cache`, `multi_device_sync_lag`, `ccs_server_cache_ttl`, `cdn_edge_cache`, `invalidation_missed` | — |
| **ELIGIBILITY_RULE_CONFLICT** | — | `region_not_in_matrix`, `trim_not_in_matrix`, `plan_tier_not_enabled`, `matrix_stale_new_model_year`, `rule_misconfig_bug`, `promo_bundle_edge` |
| **PAYMENT_WEBHOOK_LOST** | `webhook_delayed`, `payment_pending_review` | `webhook_dropped`, `duplicate_charge_no_grant`, `partial_provision` |
| **TOKEN_SCOPE** | `stale_scope`, `token_expired`, `multi_account_mismatch` | `scope_mapping_bug` |

**Tổng 27 sub_cause hiện có: 16 easy / 11 hard.**

Ghi chú:
- **`sub_cause = None`** (cue quá yếu, không chẩn được rõ) → **fallback giữ single**, không leo thang
  (route-to-human theo tinh thần abstain).
- Cả **`ELIGIBILITY_RULE_CONFLICT`** đều hard: matrix/rule nằm phía server, khách không sửa được →
  luôn ra nội bộ ngay.
- Ca biên xếp **easy** có chủ đích: `carrier_outage` (khách chờ mạng phục hồi rồi retry) và
  `ccs_server_cache_ttl`/`cdn_edge_cache`/`invalidation_missed` (khách thử reinstall trước, thất bại
  thì leo thang) — đây đúng là các ca TH3 điển hình.
- Sub_cause **mở rộng** (xem [`sub-causes-expansion.md`](./sub-causes-expansion.md)) phân loại theo
  **cùng nguyên tắc** trên khi được thêm vào `SUB_CAUSES`.
- Kiểm trên `data/sft/distilled_claude.jsonl` (964 record): bảng này cho **416 record `multi_turn`
  (easy) / 548 `single`** — xem chi tiết diff data ở [`escalation-sft-data-changes.md`](./escalation-sft-data-changes.md).

---

## 2. PP1 — Một model, hai lần gen theo "cờ chế độ" (prompt-mode)

Cùng một model, đổi hành vi bằng chỉ thị trong prompt. GĐ1 và GĐ2 là **hai lần `model.generate` khác nhau**.

### Cách chạy
- GĐ1: prompt gắn `MODE=CUSTOMER` + lời than → model chỉ nhả các bước khách.
- Bấm No → GĐ2: prompt gắn `MODE=INTERNAL` + lời than (+ câu "khách đã thử các bước, vẫn chưa được")
  → model nhả gói nội bộ.

### Các bước thực hiện chi tiết
1. **System prompt hai chế độ** — trong `ground_truth.py` thêm `SYSTEM_PROMPT_CUSTOMER` và
   `SYSTEM_PROMPT_INTERNAL` (kế thừa Appendix A, thêm phần "chỉ xuất ladder khách" / "chỉ xuất gói nội bộ").
2. **Router độ khó** — hàm `classify_difficulty(complaint) -> "easy"|"hard"|"abstain"`:
   - Cách rẻ: 1 lượt gen ngắn chỉ để lấy `{leading_rc, confidence}` rồi map sub_cause→độ khó.
   - Hoặc luật đọc cue (nếu cue đủ rõ). Trả `abstain` khi thiếu cue.
3. **`app.py` — tách `generate` theo mode:** `generate(complaint, mode)` chọn system prompt tương ứng.
   - Case dễ → gọi `generate(complaint, "customer")`, render ladder + nút "Chưa được".
   - Case khó → gọi `generate(complaint, "internal")` luôn.
4. **Nút "Chưa được"** — thêm `st.button`; khi bấm, set `st.session_state["escalated"]=True` và gọi
   `generate(complaint, "internal")`, render gói nội bộ bên dưới (hoặc thay chỗ).
5. **(Nên) nhồi "cờ mode" vào data SFT** — trong `datagen/sft.py` sinh 2 biến thể assistant cho cùng
   một lời than: một bản CUSTOMER-only, một bản INTERNAL-only, gắn `mode` vào **system prompt** (không
   vào chuỗi metadata). Nếu tin base làm-theo-chỉ-thị tốt thì có thể bỏ bước này (rủi ro model không
   tuân thủ mode).
6. **Oracle** — `oracle.py` cho `runbook_complete()` nhận `mode`: chế độ CUSTOMER chỉ kiểm các trường
   khách (why_plain/ladder/email), chế độ INTERNAL kiểm đủ trường nghiệp vụ.

### Chi phí
Train lại: **ít hoặc không** (nếu dùng instruction-following). Sửa oracle: **vừa**.
Rủi ro: model có thể "lấn" mode nếu chưa được dạy → cần bước 5 để chắc.

---

## 3. PP2 — Model chỉ nhả "lõi phân loại", code dựng view khi cần ⭐ (khuyên dùng)

Model làm phần **suy luận**; **ground_truth dựng nội dung** bằng các hàm render đã có sẵn.

### Cách chạy
- GĐ1: model đọc cue → nhả **lõi** `{leading_rc, sub_cause, confidence, evidence, difficulty}`.
  Code thấy `difficulty=easy` → `render_customer_view(core)`.
- Bấm No → GĐ2: code `render_internal_view(core)` **từ chính lõi đó** (tất định, không cần model lại;
  hoặc gọi model 1 lượt rẻ nếu muốn model tự viết RCA prose).

### Các bước thực hiện chi tiết
1. **Định nghĩa schema "lõi"** — trong `schema.py` thêm `DiagnosisCore`:
   `leading_root_cause`, `sub_cause` (nullable), `confidence`, `evidence_in_ticket`, `differential`,
   `difficulty` ("easy"|"hard"). Đây là **toàn bộ** thứ model phải sinh.
2. **Gán độ khó vào ground_truth** — thêm khoá `"difficulty"` vào từng mục của `SUB_CAUSES`
   (vd `no_signal_garage: easy`, `tcu_hardware_fault: hard`). Thêm hàm `difficulty_of(rc, sub_cause)`.
3. **Hai hàm render tất định** (module mới `slm_coach/views.py`):
   - `render_customer_view(core)` → dùng `customer_ladder_for(rc, sub_cause)` + `why_plain`
     (map từ runbook) + `customer_email`. Chỉ trường khách.
   - `render_internal_view(core)` → dùng `render_runbook()` + `resolve_sub_cause()` để dựng diagnosis
     + runbook fields + `rca_md`/`work_order_md`/`diagram_mermaid`. Đủ trường nội bộ.
4. **Regen data SFT dạng lõi** — sửa `datagen/core.py`/`sft.py` để assistant chỉ xuất `DiagnosisCore`
   JSON (bỏ phần business fields khỏi output — chúng chuyển sang code). Chạy `uv run python scripts/gen_sft.py`
   (CPU, vài phút). Train 1 lần.
5. **`app.py`** — sau khi model nhả lõi:
   - `difficulty=="easy"` → `render_customer_view` + nút "Chưa được".
   - Nút "Chưa được" → gọi `render_internal_view(core)` (tức thời).
   - `difficulty=="hard"` → `render_internal_view` ngay.
   - `abstain`/`sub_cause=None` → panel "route to human".
6. **Oracle nhẹ đi** — vì gói do code dựng từ ground_truth luôn đủ/đúng field, `runbook_complete`/
   `runbook_fidelity_ok` chuyển thành kiểm **lõi** (RC↔cue, calibration, no-fabrication). Completeness
   fidelity gần như "free".

### Chi phí
Train lại: **có**, nhưng data **đơn giản hơn** (output ngắn). Sửa oracle: **nhẹ đi**.
Honesty: **cao nhất** (số nghiệp vụ do code dựng, model hết cửa bịa). Output ngắn → nhanh, dễ parse.

### Lưu ý "cùng lúc"
Model chỉ suy luận **một lần**; nội dung nội bộ **chỉ được dựng khi bấm No** bằng code tất định →
thỏa "không sinh cả hai rồi show". Nếu bạn muốn GĐ2 **phải là model sinh mới**: cho GĐ2 gọi model lại
với lõi + chỉ thị "viết RCA/work-order", giữ nguyên phần còn lại do code dựng.

---

## 4. PP3 — Hai adapter chuyên biệt (customer-adapter / internal-adapter)

Tách hẳn hành vi thành 2 LoRA riêng.

### Cách chạy
- GĐ1 nạp `customer_adapter` → sinh bước khách.
- Bấm No → chuyển sang `internal_adapter` → sinh gói nội bộ.

### Các bước thực hiện chi tiết
1. **Hai tập data** — từ ground_truth sinh `train_customer.jsonl` (assistant = ladder khách) và
   `train_internal.jsonl` (assistant = gói nội bộ), cùng lời than gốc.
2. **Hai config train** — `configs/sft_customer.yaml`, `configs/sft_internal.yaml`; chạy `train_sft.py`
   hai lần → `checkpoints/sft_customer/best`, `checkpoints/sft_internal/best`.
3. **Loader hỗ trợ hot-swap** — trong `app.py`, `load_model()` nạp base một lần, giữ 2 `PeftModel`
   (hoặc `set_adapter()` nếu dùng nhiều adapter trên cùng base). GĐ1 dùng customer, GĐ2 `set_adapter("internal")`.
4. **Nút "Chưa được"** → đổi adapter đang hoạt động rồi `generate` lại.
5. **Oracle** — chấm riêng: output customer-adapter kiểm trường khách; internal-adapter kiểm đủ nghiệp vụ.

### Chi phí
Train lại: **nặng nhất** (2 lần train + swap runtime + gấp đôi checkpoint). Sửa oracle: **vừa**.
Tách bạch nhất nhưng tốn nhất — **thường thừa cho PoC**.

---

## 5. PP4 — Hội thoại đa lượt: leo thang là lượt 2 (khuyên nếu muốn "gen thật" ở GĐ2)

Coi "No" như một **lượt chat tiếp theo** — rất tự nhiên, tái dùng cơ chế multi-turn của `coach_app.py`.

### Cách chạy
- Lượt 1: lời than → model nhả bước khách.
- Khách bấm No → hệ thống nối lượt user "Các bước trên chưa xử lý được" → Lượt 2: model nhả gói nội bộ
  (được điều kiện hoá bởi ngữ cảnh lượt 1: RC đã nghĩ, các bước đã thử).

### Các bước thực hiện chi tiết
1. **Regen data thành hội thoại 2 lượt** — trong `datagen/`, cho nhánh dễ→leo thang sinh record
   `conversation_type: "multi"`:
   - turn 1 (assistant) = ladder khách;
   - turn user chèn "các bước trên chưa xử lý được";
   - turn 2 (assistant) = gói nội bộ.
   Case khó vẫn là single-turn ra thẳng gói nội bộ.
2. **Masking đa lượt** — bật `assistant_only_loss` để tính loss trên **cả hai** lượt assistant
   (cơ chế `iter_assistant_spans()` trong `data/formatting.py` đã hỗ trợ — chỉ cần data đúng dạng).
3. **Train** — `train_sft.py` như cũ; data đã là multi-turn.
4. **`app.py` giữ lịch sử hội thoại** — như `coach_app.py`: `st.session_state.history`.
   - GĐ1: gửi `[system, user(complaint)]` → hiển thị lượt 1 + nút "Chưa được".
   - Nút "Chưa được" → append `user("các bước trên chưa xử lý được")` → gọi model lượt 2 → hiển thị gói nội bộ.
5. **Oracle** — chấm theo **từng lượt**: lượt 1 kiểm trường khách, lượt 2 kiểm đủ nghiệp vụ.

### Chi phí
Train lại: **có** (data 2 lượt). Sửa oracle: **vừa**.
Đúng tinh thần "gen 2 giai đoạn riêng biệt" nhất về mặt model; GĐ2 là generation thật, có ngữ cảnh.

---

## 6. So sánh

| | Model làm gì | GĐ2 là gen thật? | Train lại | Sửa oracle | Độ sạch/honesty |
|---|---|---|---|---|---|
| **PP1** prompt-mode | sinh 1 gói/giai đoạn | ✅ | ít/không | vừa | trung bình |
| **PP2** lõi+render ⭐ | suy luận 1 lần, code dựng | tùy chọn | có (data gọn hơn) | **nhẹ đi** | **cao nhất** |
| **PP3** 2 adapter | 2 model chuyên biệt | ✅ | **nặng (2×)** | vừa | cao |
| **PP4** multi-turn | 2 lượt chat | ✅ | có (data 2 lượt) | vừa | cao |
