# Thay đổi data SFT cho leo thang 2 giai đoạn (PP4)

> Mô tả **những gì thay đổi trong `data/sft/distilled_claude.jsonl`** để bộ SFT đáp ứng phương pháp
> **PP4 — hội thoại đa lượt** (xem [`escalation-methods.md`](./escalation-methods.md)).
>
> Tài liệu này chỉ nói về **mức record/data**, không mô tả thay đổi code sinh. Nội dung train vẫn
> **tiếng Anh** (spec §0); giải thích tiếng Việt.

## Mục tiêu

Một model duy nhất, đọc complaint → **tự phân biệt khó/dễ** ở lượt 1, và với case dễ thì **sinh thêm
gói nội bộ ở lượt 2** sau khi khách nói "vẫn chưa được". Ba tình huống:

| TH | Đường đi | Kết thúc |
|---|---|---|
| **TH1** | sub_cause **dễ** → trả khách → khách chịu | dừng ở lượt 1 (runtime) |
| **TH2** | sub_cause **khó** → trả nội bộ ngay | 1 lượt |
| **TH3** | sub_cause **dễ** → trả khách → khách **không chịu** → trả nội bộ | leo thang (lượt 2) |

> TH1 và TH3 dùng **chung một record** (dễ → 2 lượt). TH1 chỉ là "record dừng ở lượt 1" lúc runtime,
> nên data **không** tạo record riêng cho TH1.

## Hiện trạng file `distilled_claude.jsonl`

- 964 record. **960 record `single` (3 message)** + 4 record `multi_turn` (5 message).
- ⚠️ 4 record `multi_turn` sẵn có là kiểu **hỏi-lại-làm-rõ** (turn1 = `INSUFFICIENT_EVIDENCE` →
  khách bổ sung chi tiết → turn2 = chốt RC). **Đây KHÔNG phải leo thang PP4** — đừng nhầm làm khuôn.
- Mỗi record easy hiện tại: `assistant` cuối là **một cục JSON 16 key** trộn lẫn field nội bộ và
  field khách (`why_plain`, `customer_self_service` ladder, `artifacts.customer_email`).

Cấu trúc key hiện tại của cục assistant JSON:
```
diagnosis · runbook_id · why_plain · why_technical · owner_team · support_contact ·
escalation · fix_steps · eta_ttr · severity · priority · churn_risk · compensation ·
similar_incident · customer_self_service · artifacts
```

## Tiêu chí phân loại easy / hard (quyết record nào đổi)

Phân loại bằng **khóa `sub_cause` → tra bảng tường minh**, KHÔNG suy từ text (`fix_steps` /
`escalate_note`) — heuristic text bỏ sót nhiều ca easy (vd `webhook_delayed`, `token_expired`).

> **Nguồn sự thật duy nhất:** bảng `sub_cause → easy/hard` (16 easy / 11 hard) nằm ở
> [`escalation-methods.md` §1b](./escalation-methods.md#1b-phân-loại-sub_cause-dễ--khó-bảng-tường-minh).
> Không chép lại ở đây để tránh lệch.

Cách áp dụng khi transform mỗi record:
- Lấy `diagnosis.sub_cause` → tra bảng: `easy` → `multi_turn` (5 msg); `hard` → giữ `single`.
- `sub_cause = None` (5 record, cue quá yếu) → **fallback giữ `single`**, không leo thang.
- Đã kiểm trên `distilled_claude.jsonl`: **416 record → `multi_turn`, 548 → `single`**.

## Thay đổi A — record sub_cause EASY: `single` (3 msg) → `multi_turn` (5 msg)

**Trước:**
```
conversation_type: "single"
messages = [
  system,
  user(complaint),
  assistant(<think> + JSON 16-key GỘP)        ← khách + nội bộ chung 1 cục
]
```

**Sau:**
```
conversation_type: "multi_turn"
messages = [
  system,                                       ← giữ nguyên
  user(complaint),                              ← giữ nguyên
  assistant(<think> + JSON CHỈ field khách),    ← lượt 1 (view khách)
  user("I tried those steps and it still isn't working."),  ← MESSAGE MỚI
  assistant(<think> + JSON field nội bộ)        ← lượt 2 (leo thang)
]
```

**Field JSON đi đâu** (không viết mới — tách cục 16-key sẵn có):

| Lượt 1 — assistant KHÁCH | Lượt 2 — assistant NỘI BỘ |
|---|---|
| `why_plain` | `diagnosis` (leading_root_cause, confidence, differential, evidence_in_ticket, to_confirm, sub_cause) |
| `customer_self_service` (ladder) | `runbook_id`, `why_technical`, `owner_team`, `support_contact`, `escalation` |
| `customer_email` (lấy từ `artifacts.customer_email`) | `fix_steps`, `eta_ttr`, `severity`, `priority`, `churn_risk` |
| | `compensation`, `similar_incident`, `artifacts` (rca_md, work_order_md, diagram_mermaid) |

**Câu user chèn ở lượt 2** (bản neo; có thể có vài biến thể để không memorize):
> "I tried those steps and it still isn't working."

### Quy tắc phân tag: field nào cho khách, field nào nội bộ

> **Nguyên tắc:** tag khách = thứ **đưa thẳng cho khách hàng** đọc/làm được; tag nội bộ = tư liệu
> nghiệp vụ agent xử lý, **không cho khách thấy**.

**Chỉ 3 field cho KHÁCH (lượt 1):**

| Field | Vì sao là của khách |
|---|---|
| `why_plain` | Lời giải thích viết cho khách, giọng khách, không thuật ngữ nội bộ |
| `customer_self_service` | Bậc thang bước khách **tự làm được** — chính là "câu trả lời cho khách" |
| `customer_email` | Văn bản gửi thẳng cho khách |

**Tất cả field còn lại → NỘI BỘ (lượt 2):** `diagnosis`, `runbook_id`, `why_technical`, `owner_team`,
`support_contact`, `escalation`, `fix_steps`, `eta_ttr`, `severity`, `priority`, `churn_risk`,
`compensation`, `similar_incident`, `artifacts` (rca_md, work_order_md, diagram_mermaid).

> **Quy tắc gọn:** 3 field khách = `why_plain` + `customer_self_service` + `customer_email`.
> Còn lại tất cả → nội bộ.

**⚠️ Bẫy 1 — `fix_steps` ≠ `customer_self_service`:** cả hai đều là "các bước" nhưng khác tag.
- `customer_self_service` → **KHÁCH**: bậc thang an toàn (có `tier`/`verify`/`if_fails`), viết cho
  người dùng cuối ("mở app, refresh, đăng nhập lại…").
- `fix_steps` → **NỘI BỘ**: quy trình khắc phục của agent/kỹ sư ("Re-push the entitlement", "Verify
  the TCU acknowledges") — khách không tự làm được. **Đừng bỏ `fix_steps` vào lượt khách.**

**⚠️ Bẫy 2 — `customer_email` đang nằm trong `artifacts`:** phải **kéo `artifacts.customer_email` lên
lượt khách**; phần `artifacts` còn lại (rca_md, work_order_md, diagram_mermaid) ở lại lượt nội bộ.

> `why_plain` có thể **lặp ở cả 2 lượt** nếu muốn lượt nội bộ tự đủ ngữ cảnh cho oracle chấm — lựa
> chọn nhỏ, không bắt buộc.

## Thay đổi B — record sub_cause HARD: **không đổi**

Giữ nguyên `single` 3 message, `assistant` = cục JSON đầy đủ như hiện tại (chính là "lượt nội bộ").
Ví dụ toàn bộ `eligibility` đều hard → **không động tới**.

## Không đổi

- `system`, `complaint`, và toàn bộ **nội dung** đều tái dùng — chỉ **phân phối lại** vào 2 lượt +
  chèn 1 câu user.
- Metadata (`id`, `mode`, `persona`, `lang`, `version`, `audit_status`) giữ nguyên.
- Group `abstention`, `differential`, `distractor` giữ `single` (không leo thang).
- 4 record `multi_turn` hỏi-lại-làm-rõ giữ nguyên.

## Tóm tắt diff ở mức file

| Thứ | Trước | Sau |
|---|---|---|
| `conversation_type` (record easy) | `"single"` | `"multi_turn"` |
| số message (record easy) | 3 | 5 |
| vị trí `why_plain` / `customer_self_service` / `customer_email` | trong cục nội bộ | **tách sang lượt 1** |
| lượt `user` thứ 2 ("vẫn chưa được") | không có | **thêm mới** giữa 2 assistant |
| record hard | 3 msg gộp | **y nguyên** |
| record abstention / differential / distractor | single | **y nguyên** |

## Ghi chú triển khai (bước tiếp theo, chưa làm)

1. **Phạm vi group**: mặc định chỉ nhóm chẩn đoán chính (5 RC mode) áp 2-lượt cho nhánh easy. Cân nhắc
   có mở rộng cho `differential` / `distractor` không (chúng cũng nhả gói resolution).
2. **Cân bằng**: sau khi tách, đếm lại số record `multi_turn` vs `single` để đảm bảo mỗi nhánh đủ đại
   diện (nhất là hard-only RC như eligibility không sinh thêm lượt).
3. **Masking**: record 2 lượt phải tính loss trên **cả hai** assistant turn (`multiturn_masking`).
4. **Oracle khi regen**: chấm **theo từng lượt** — lượt khách kiểm field khách (ladder ≥3 rung,
   no over-promise), lượt nội bộ kiểm đủ 5 rule nghiệp vụ.
5. **Regen**: sinh lại `distilled_claude.jsonl` rồi chạy lại `scripts/split_holdout.py` để cập nhật
   `data/holdout/`. Không sửa jsonl bằng tay.
