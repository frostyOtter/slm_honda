# Kịch bản demo — Honda Entitlement Resolver

Chạy: `./run_demo_mock.sh` (chế độ MOCK, luôn đúng & ổn định — khuyến nghị cho demo khách xem)
hoặc `./run_demo.sh` (chế độ SLM thật, cần GPU, xem log để biết engine đang chạy).

Mở 2 tab: **`/customer`** (chat khách hàng) và **`/services`** (hàng đợi nội bộ) để so sánh.

---

## 1. Ca DỄ #1 — TCU_OFFLINE (garage/no signal)

**Complaint** (dán vào ô chat `/customer`):
> I bought Remote Start 3 days ago and it still won't work. My car has been parked in my
> building's underground garage all week. When I tap remote start in the app it just spins
> and then times out. The subscription itself shows active though.

**Kỳ vọng:**
- `/customer`: chat hiện hiệu ứng "đang gõ" (~15s), rồi trả **thẻ giải pháp** (card) với các bước tự
  xử lý — không tạo ticket ngay (khách được hỏi "Did these steps help?").
- `/services`: nếu bấm "Need an agent" ở bước trên → ticket mới xuất hiện với:
  - Root cause: **TCU_OFFLINE** (Vehicle offline), Runbook **RB-TCU-04**, Difficulty **easy**,
    Confidence **0.78**
  - Evidence in ticket: trích đúng "bought Remote Start 3 days ago", "underground garage",
    "spins and times out", "subscription itself shows active"
- **Điểm nhấn:** model chỉ dựa vào cue trong câu (không bịa số liệu/telemetry) — chỉ tài
  ("Diagnosis is grounded only in cues...") hiển thị rõ trong UI.

---

## 2. Ca DỄ #2 — ENTITLEMENT_CACHE_STALE (active trên web, chưa sync app)

**Complaint:**
> I think there's a sync issue? The app says subscribe but my account online shows it active
> and I was using it fine two days ago. Refreshing helps temporarily.

**Kỳ vọng:**
- Root cause: **ENTITLEMENT_CACHE_STALE**, Runbook **RB-CACHE-02**, Confidence **0.74**
- **Điểm nhấn:** so sánh với ca #1 — cue khác biệt (đây là "đã dùng được trước đó, cache tạm
  refresh được" chứ không phải "chưa từng kết nối được") → model phân biệt đúng 2 root cause
  dễ nhầm lẫn.

---

## 3. Ca KHÓ — ELIGIBILITY_RULE_CONFLICT (đã trả tiền vẫn bị chặn)

**Complaint:**
> i paid, i have the email receipt, but the app still wants me to subscribe. it's a touring
> package on a CR-V in the western region. it's been like this nonstop.

**Kỳ vọng:**
- `/customer`: KHÔNG trả thẻ tự xử lý — chuyển thẳng nội bộ ngay (ca khó, cần agent), khách
  nhận tin nhắn "case này cần đội kỹ thuật kiểm tra".
- `/services`: ticket xuất hiện ngay (không cần khách bấm "Need an agent"):
  - Root cause: **ELIGIBILITY_RULE_CONFLICT**, Runbook **RB-ELIG-05**, Difficulty **hard**,
    Confidence **0.72**
- **Điểm nhấn:** luồng PP4 tự động phân loại DỄ/KHÓ — ca này liên quan rule gói/vùng nên luôn
  đi thẳng cho nhân viên, không tự xử lý qua chat.

---

## 4. Ca ABSTAIN — không đủ thông tin (honesty/no hallucination)

**Complaint:**
> the app crashes the second I open the remote tab. can't even get to the feature to try it.

**Kỳ vọng:**
- Ticket: Difficulty **abstain**, Confidence **0.35** (≤0.45 theo quy tắc calibration), Runbook
  trống.
- Tiêu đề ticket vẫn hiện tên RC khả nghi nhất (model không chắc chắn nhưng vẫn đưa gợi ý), kèm
  chip Difficulty=abstain + Confidence thấp để nhân viên biết đây là suy đoán, không phải kết
  luận chắc chắn.
- **Điểm nhấn quan trọng nhất của cả demo:** đây là input KHÔNG có cue rõ ràng (crash app không
  khớp cue nào trong 3 root cause) — model **từ chối kết luận bừa** thay vì đoán đại một RC với
  confidence cao. Đây chính là hành vi "calibrated abstention" chống hallucination mà cả dự án
  hướng tới.

---

## Gợi ý dẫn dắt khi demo cho khách/sếp

1. Mở đầu bằng ca #1 và #2 liền nhau — nhấn mạnh model phân biệt được 2 root cause DỄ NHẦM chỉ
   qua cách diễn đạt khác nhau trong câu phàn nàn (không có mã lỗi, không có log).
2. Qua ca #3 — cho thấy hệ thống tự động định tuyến DỄ/KHÓ, không phải mọi thứ đều tự động trả
   lời khách.
3. Kết bằng ca #4 — đây là ca "gây ấn tượng" nhất: model biết dừng lại khi không chắc, thay vì
   bịa ra một kết luận nghe hợp lý. Nhấn mạnh: đây là lý do dự án đo KPI "no-fabrication" và
   "abstention hallucination" riêng, không chỉ đo độ chính xác RC.
4. Nếu có thời gian, mở tab `/services`, bấm "Override RC" trên 1 ticket để cho thấy nhân viên
   luôn có quyền sửa tay khi model sai.
