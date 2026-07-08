# Đoạn thuyết trình demo — Honda Entitlement Resolver (PoC6)

> Dùng đoạn này để MỞ ĐẦU buổi demo (đọc hoặc diễn giải tự nhiên), trước khi chuyển sang
> `docs/demo_script.md` để chạy từng ca cụ thể trên UI.

---

## 1. Mở đầu — vấn đề đang giải quyết (30-45s)

"Hiện tại, khi khách hàng Honda gặp lỗi tính năng kết nối (Remote Start, entitlement...), họ
chỉ mô tả bằng lời — không có mã lỗi, không có log kỹ thuật. Nhân viên hỗ trợ phải tự đọc,
tự đoán nguyên nhân gốc, rồi tra đúng runbook để xử lý. Việc này chậm, phụ thuộc kinh nghiệm
cá nhân, và dễ sai khi hai nguyên nhân có triệu chứng na ná nhau.

Demo hôm nay giới thiệu một mô hình ngôn ngữ nhỏ (SLM) được huấn luyện riêng để làm đúng một
việc: đọc câu phàn nàn thô của khách, và tự suy luận ra nguyên nhân gốc — chỉ dựa vào các
'cue' (manh mối ngôn ngữ) trong câu, giống cách một kỹ thuật viên giỏi sẽ đọc."

## 2. Giải pháp — mô hình hoạt động thế nào (45-60s)

"Mô hình là **closed-book** — nghĩa là nó không được tra cứu log hệ thống hay gọi API tại thời
điểm suy luận. Toàn bộ kiến thức về 3 nguyên nhân gốc, 3 runbook tương ứng, và ma trận điều
kiện đủ-điều-kiện (eligibility) đã được huấn luyện vào bên trong mô hình từ dữ liệu tổng hợp
có kiểm định (ground truth + oracle chấm điểm tự động).

Với mỗi complaint, mô hình trả về một **gói giải quyết đầy đủ**:
- phần suy luận `<think>` — chỉ dùng cue có trong câu, không bịa số liệu hay telemetry,
- chẩn đoán JSON: root cause, độ tin cậy (confidence), độ khó (easy/hard/abstain),
- các trường nghiệp vụ theo đúng runbook — để nhân viên có thể hành động ngay.

Quan trọng nhất: mô hình có khả năng **biết dừng lại khi không đủ thông tin** (abstain) thay vì
đoán bừa. Đây là điểm khác biệt lớn nhất so với một chatbot thông thường."

## 3. Hai màn hình demo — cái gì hiện ra, và nó nghĩa là gì

"Chúng ta mở song song 2 tab vì đây là 2 góc nhìn của cùng một lần chẩn đoán — khách hàng chỉ
thấy phần thân thiện, nhân viên thấy toàn bộ 'hộp đen' suy luận để kiểm chứng được."

### Tab `/customer` — góc nhìn khách hàng

- **Ca DỄ (easy)** → trả về một **thẻ giải pháp**, gồm:
  - *Tiêu đề vấn đề* (`rc_label`) — tên thân thiện, KHÔNG lộ mã kỹ thuật nội bộ (khách không
    cần biết "TCU_OFFLINE" là gì).
  - *Ước tính thời gian xử lý* (nếu có).
  - *Giải thích ngắn* (`why_plain`) — vì sao hệ thống nghĩ đây là vấn đề này, viết bằng ngôn
    ngữ đời thường, không thuật ngữ.
  - *Các bước tự xử lý* ("Steps to try") — mỗi bước có hành động cụ thể + thời gian dự kiến.
  - Sau khi hiện xong, hỏi khách **"Did these steps help?"** → *Yes* thì kết thúc, *No* thì mới
    tạo ticket nội bộ (escalate).
- **Ca KHÓ (hard) hoặc ABSTAIN** → KHÔNG hiện thẻ tự xử lý — chuyển thẳng ("handoff") ngay:
  khách nhận một tin nhắn + mã ticket, biết ca của mình đã được chuyển cho đội hỗ trợ.
- **Ý nghĩa:** tab này mô phỏng đúng trải nghiệm khách hàng thật — chỉ thấy ngôn ngữ thân
  thiện; và ca khó/mơ hồ luôn được đẩy cho người, không bao giờ tự "liều" trả lời khách.

### Tab `/services` — góc nhìn nhân viên nội bộ

- **Hàng đợi (bên trái):** danh sách ticket được tạo ra từ tab khách hàng — mỗi thẻ hiện tên
  khách, thời gian, trích đoạn complaint, trạng thái (pill), cặp root cause + runbook, và một
  chấm màu ưu tiên theo độ khó.
- **Panel chi tiết (bấm vào 1 ticket, bên phải):**
  - Mã ticket + thời gian tạo.
  - Tên root cause hiệu lực, cùng 3 chip: **Runbook ID**, **Difficulty** (easy/hard/abstain),
    **Confidence** (0–1 — độ tin cậy đã hiệu chỉnh/calibrated, không phải xác suất thô).
  - **"Customer complaint"** — nguyên văn câu phàn nàn, để nhân viên đối chiếu.
  - **"Differential diagnosis"** — danh sách CÁC ứng viên root cause khác nhau kèm % và lý do
    (`why`) cho từng ứng viên → cho thấy model đã *cân nhắc nhiều khả năng*, không chỉ chốt
    một câu trả lời rồi thôi.
  - **"Evidence in ticket (cue-grounded)"** — trích dẫn nguyên văn các cụm từ trong complaint
    mà model dùng làm bằng chứng → chứng minh model không bịa, chỉ dựa trên manh mối có thật
    trong lời khách nói.
  - Banner cố định: *"Diagnosis is grounded only in cues... no invented telemetry"* — nhắc lại
    cam kết honesty ngay trên UI, không chỉ nói suông.
  - **"Owner team"** + checklist "cần xác nhận thêm" — đội nào sẽ xử lý, và các điểm nhân viên
    cần kiểm tra thêm trước khi đóng ticket theo đúng runbook.
  - **"Customer email"** — bản nháp email trả lời khách, soạn sẵn đúng theo runbook, nhân viên
    có thể gửi luôn hoặc chỉnh sửa tay.
  - Nút **"Mark resolved"** để đóng ticket (ticket biến mất khỏi hàng đợi đang chờ xử lý).
- **Ý nghĩa:** tab này phơi bày toàn bộ quá trình suy luận (differential + evidence + honesty
  banner) một cách minh bạch, để nhân viên **tin tưởng và kiểm chứng được** kết luận của model,
  thay vì nhận một câu trả lời mù mờ không giải thích được."

## 4. Vì sao quan trọng — giá trị nghiệp vụ (30s)

"Ba lợi ích cụ thể:
1. **Tốc độ** — phân loại tức thì, không phải chờ nhân viên đọc và tra cứu tay.
2. **Nhất quán** — không còn phụ thuộc kinh nghiệm từng người, luôn theo đúng runbook chuẩn.
3. **An toàn/trung thực** — mô hình không tự bịa ra bằng chứng kỹ thuật không có thật, và biết
   chuyển ca khó/mơ hồ cho con người thay vì tự quyết định sai."

## 5. Chuyển sang demo trực tiếp (câu dẫn)

"Bây giờ tôi sẽ demo trực tiếp 4 tình huống: hai ca dễ dễ gây nhầm lẫn với nhau, một ca khó cần
chuyển thẳng cho nhân viên, và một ca mà mô hình phải từ chối kết luận vì không đủ manh mối.
Chúng ta sẽ mở song song hai màn hình — `/customer` (góc nhìn khách hàng) và `/services`
(hàng đợi nội bộ) — để thấy được cả hai phía của hệ thống."

*(→ chuyển sang chạy `./run_demo_mock.sh` hoặc `./run_demo.sh`, dùng các input trong
`docs/demo_input_cases.txt` hoặc `docs/demo_script.md`.)*

## 6. Kết luận sau khi chạy hết 4 ca (30s)

"Tóm lại: mô hình phân biệt đúng hai nguyên nhân dễ nhầm chỉ qua cách diễn đạt, tự động định
tuyến ca khó cho nhân viên, và — quan trọng nhất — biết nói 'tôi không chắc' thay vì bịa một
câu trả lời nghe hợp lý. Đây chính là lý do dự án đo riêng các chỉ số honesty như
'no-fabrication rate' và 'abstention hallucination', không chỉ đo độ chính xác root cause.
Nhân viên vẫn luôn có quyền override tay khi mô hình sai — mô hình là công cụ hỗ trợ, không
thay thế quyết định cuối cùng của con người."

---

## Gợi ý trả lời câu hỏi thường gặp (Q&A)

- **"Mô hình có gọi API/tra log thật không?"** → Không. Closed-book hoàn toàn — không có serving/
  inference-runtime tại thời điểm chạy, đây là điểm khác với RAG.
- **"Sao không dùng RAG cho chắc ăn?"** → RAG (baseline so sánh trong demo) chỉ copy nguyên nhân
  từ ca gần giống nhất trong lịch sử → sai ngay khi cue bị đảo ngược, và không bao giờ biết
  abstain. SLM học được cách suy luận từ cue, không chỉ tìm kiếm tương tự.
- **"Độ chính xác thế nào?"** → Xem báo cáo KPI oracle (`outputs/eval/<run>/report.md`): độ chính
  xác RC, cue-faithfulness, no-fabrication rate, calibration, abstention hallucination — tất cả
  đo bằng oracle xác định, không phải LLM chấm điểm chủ quan.
- **"Dữ liệu huấn luyện lấy từ đâu?"** → 100% tổng hợp từ ground truth nội bộ, được oracle kiểm
  định từng mẫu trước khi đưa vào training — không dùng dữ liệu khách hàng thật.
