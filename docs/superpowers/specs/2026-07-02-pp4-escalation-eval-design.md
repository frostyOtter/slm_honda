# Thiết kế: Eval cho PP4 (leo thang 2 giai đoạn) — Hướng A

- **Ngày:** 2026-07-02
- **Trạng thái:** Design (chờ review)
- **Liên quan:** [`docs/escalation-methods.md`](../../escalation-methods.md) §5 (PP4), §1b (bảng độ khó)
- **Phạm vi:** eval offline (oracle KPIs) cho model được train theo PP4. **Không** đụng train data
  (đã đúng shape PP4) hay app runtime.

---

## 1. Bối cảnh & vấn đề

Model được train theo **PP4**: ca **easy** → hội thoại 2 lượt (lượt 1 = ladder khách, lượt 2 = gói
nội bộ sau khi khách bấm "Chưa được"); ca **hard/abstain** → single-turn ra thẳng gói nội bộ.

Eval hiện tại ([`src/slm_coach/eval/honda.py`](../../../src/slm_coach/eval/honda.py)) **single-turn**:
dựng prompt `[system, user(complaint)]`, chấm output như một gói nội bộ monolithic
(`diagnosis` + runbook + `customer_self_service` + artifacts trong **một** JSON). Hai điểm lệch với PP4:

1. **Không đi lượt 2.** Model PP4 gặp ca easy nhả **ladder khách** ở lượt 1 (không có `diagnosis`) →
   `parse_output` → `pred_rc = PARSE_FAIL` → chấm **sai RC** dù ladder đúng. Nghịch lý: `self_service_ok`
   vẫn `True`.
2. **Gold thiếu nhãn độ khó.** `gold_test.jsonl` không có `sub_cause`/`difficulty` (150/180 có
   `sub_cause=None`, 30 abstain), `SUB_CAUSES` trong ground_truth chưa có khoá `difficulty` → harness
   không biết ca nào đi 2 lượt để chấm định tuyến.

## 2. Mục tiêu / Không làm

**Mục tiêu**
- Eval phản ánh đúng luồng PP4: easy → chấm **2 lượt**; hard/abstain → chấm **1 lượt**.
- Chấm được **định tuyến** (lượt 1 đúng dạng theo độ khó) + **chất lượng từng lượt**.
- Đọc được độ phủ **3 trường hợp TH1/TH2/TH3** trong report.
- **Chỉ điểm DPO**: cho biết cause nào yếu **theo failure-mode nào** để nhắm gen DPO
  (`bad_type × mode`) — khép vòng SFT-eval → DPO.
- Gold **auto-gen** từ ground_truth (tất định, seed 999) — không gán nhãn tay (trừ `eval_hard`).

**Không làm (YAGNI)**
- Không mô phỏng quyết định "chịu/không chịu" của khách runtime (đó là hành vi người dùng + test app).
- Không tách reference thành 2 file (Hướng B) — dùng reference monolithic + route field.
- Không giữ tương thích eval single-turn cho PP1/PP2/PP3 (đã chốt PP4).
- Không đổi train data / split.

## 3. Ba trường hợp và cách eval map

Nhắc lại §5: **TH1** (easy→khách→chịu→dừng), **TH2** (hard→nội bộ ngay), **TH3** (easy→khách→"Chưa
được"→leo thang nội bộ). TH1 và TH3 **giống hệt ở phía model** tại lượt 1; chỉ khác cú bấm runtime.

Model chỉ sinh **2 loại lượt**: (a) turn-1 customer (easy), (b) gói nội bộ (turn-1 hard / turn-2 easy).
Eval map sang 3 TH như sau — **một ca easy phủ đồng thời TH1 (lăng kính lượt 1) và TH3 (lăng kính
lượt 2)**; một ca hard = TH2:

| TH | Nguồn chấm | Kiểm |
|---|---|---|
| **TH1** | lượt 1 của ca easy | customer view **tự đứng vững**: `self_service_ok`, có `why_plain`/`customer_email`, **KHÔNG rò rỉ `diagnosis`/`runbook`**, no-fabrication |
| **TH2** | lượt 1 của ca hard | gói nội bộ thẳng: RC accuracy, runbook completeness/fidelity, calibration, cue, artifacts |
| **TH3** | lượt 2 của ca easy | gói nội bộ sau escalation: cùng bộ KPI nội bộ như TH2 |

## 4. Thiết kế gold data (Hướng A)

### 4.1 Record schema — thêm 2 field

Giữ nguyên `messages` (complaint) và `reference` (monolithic, đã chứa **cả** trường khách lẫn nội bộ).
Chỉ **thêm** `sub_cause` (cụ thể) + `difficulty`:

```jsonc
{
  "id": "eval-00000",
  "mode": "tcu_offline",
  "leading_root_cause": "TCU_OFFLINE",
  "sub_cause": "no_signal_garage",   // MỚI — auto chọn lúc gen
  "difficulty": "easy",               // MỚI — auto map từ §1b: "easy" | "hard" | "abstain"
  "messages": [{"role": "user", "content": "..."}],
  "reference": "<think>...</think>{ diagnosis, runbook_id, why_plain, customer_self_service:[...], fix_steps, artifacts:{...} }",
  "persona": "internal_agent"
}
```

### 4.2 Nguồn sự thật độ khó

Thêm `difficulty` vào **từng entry `SUB_CAUSES`** trong
[`ground_truth.py`](../../../src/slm_coach/ground_truth.py) theo đúng bảng §1b (16 easy / 11 hard), +
hàm `difficulty_of(rc, sub_cause) -> "easy"|"hard"|"abstain"`. Đây là nguồn duy nhất; cả gen lẫn
harness dùng chung (tránh trôi lệch). `sub_cause=None`/abstain → `"abstain"`.

### 4.3 Thay đổi generator

Trong [`datagen/evalset.py`](../../../src/slm_coach/datagen/evalset.py) `generate_eval`: thay
`build_case(rng, label)` bằng việc **chọn 1 `sub_cause` cụ thể** cho `label` (build_case đã hỗ trợ tham
số `sub_cause`), tính `difficulty` qua `difficulty_of`, và truyền thêm `sub_cause`+`difficulty` vào
`gold_record` ([`datagen/records.py`](../../../src/slm_coach/datagen/records.py) — mở rộng chữ ký để
nhận 2 field mới). Abstention → `difficulty="abstain"`. Seed 999 giữ nguyên (tất định).

### 4.4 Độ phủ / phân bố

Với mỗi RC, gen phải rải **cả easy lẫn hard** để phủ TH1/TH3 (easy) và TH2 (hard):

| RC | Có easy? | Có hard? |
|---|---|---|
| TCU_OFFLINE | ✅ (6 sub) | ✅ (`tcu_hardware_fault`) |
| ENTITLEMENT_CACHE_STALE | ✅ (5) | — (toàn easy) |
| ELIGIBILITY_RULE_CONFLICT | — | ✅ (6, toàn hard) |
| PAYMENT_WEBHOOK_LOST | ✅ (2) | ✅ (3) |
| TOKEN_SCOPE | ✅ (3) | ✅ (1) |
| (abstention) | — | — (difficulty=abstain) |

Gen xoay vòng sub_cause trong mỗi RC (deterministic theo rng) để cả easy và hard đều xuất hiện. Giữ
tổng 180 (gold_test). Report per-slice + per-`difficulty` để lộ độ phủ.

### 4.5 `eval_hard`

20 câu viết tay đã có `leading_root_cause`. **Thêm tay** `difficulty` cho từng tuple `EVAL_HARD`
(easy/hard/abstain theo cue ẩn). Các ca `INSUFFICIENT_EVIDENCE` → `abstain`. Không có `reference` →
chấm structural + RC như hiện tại, nhưng theo luồng độ khó tương ứng.

## 5. Thiết kế harness (`honda.py`)

### 5.1 Điều phối lượt theo `difficulty`

```
với mỗi case:
  turn1 = generate([system, user(complaint)])
  nếu difficulty == "easy":
      score_turn1_customer(turn1)                       # KPI khách (TH1)
      turn2 = generate([system, user(complaint), assistant(turn1),
                        user("I tried those steps and it still isn't working.")])
      score_turn2_internal(turn2)                       # KPI nội bộ (TH3)
  ngược lại (hard | abstain):
      score_turn1_internal(turn1)                       # KPI nội bộ (TH2 / abstain)
  score_routing(turn1, difficulty)                       # KPI định tuyến
```

**Câu leo thang phải khớp training verbatim**: `"I tried those steps and it still isn't working."`
(chuỗi dùng trong 416 record multi_turn) để đúng phân bố model đã học.

### 5.2 Route field (cùng 1 reference monolithic)

- **KPI khách (lượt 1 easy)** — parse output khách: `self_service_ok`, có `why_plain`, có
  `artifacts.customer_email` (hoặc trường email), grounded, no-fabrication. **Không** so RC.
- **KPI nội bộ (lượt 2 easy / lượt 1 hard)** — như hiện tại: RC accuracy vs `leading_root_cause`,
  `runbook_complete`, `runbook_fidelity_ok`, calibration, cue faithfulness, artifacts.
  - Tinh chỉnh `_ARTIFACT_KEYS` cho lượt nội bộ: `(rca_md, work_order_md, diagram_mermaid)` —
    **bỏ `customer_email`** khỏi nhóm nội bộ (email thuộc lượt khách).

### 5.3 KPI mới

- **routing_accuracy** — lượt 1 đúng dạng theo `difficulty`:
  - easy → có `customer_self_service`, **không** có `diagnosis` (→ correct)
  - hard → có `diagnosis` với `leading_root_cause ∈ ROOT_CAUSES`
  - abstain → có `diagnosis` với `leading_root_cause == INSUFFICIENT_EVIDENCE`
- **th1_self_contained_rate** — trong ca easy, lượt 1 **không rò rỉ** trường nội bộ
  (`diagnosis`/`runbook_id`/`fix_steps`/`rca_md`/`work_order_md`), đảm bảo "khách chịu thì dừng được".

### 5.4 Schema kết quả

`SampleEval` thêm: `difficulty`, `case_type` (`TH1|TH2|TH3|abstain`), `routing_ok`,
`turn1_customer_ok`, `turn2_internal_scored` (bool), `overpromise_free` (bool). Các cờ per-sample này
là nguồn cho bảng failure-mode §5.6. Với easy, các cờ nội bộ (RC/runbook) lấy từ
**lượt 2**; các cờ khách lấy từ **lượt 1**. `HondaReport` thêm `routing_accuracy`,
`th1_self_contained_rate`, và breakdown `per_case_type`.

### 5.5 Báo cáo

`report.md` thêm bảng **per `case_type`** (TH1/TH2/TH3/abstain: n, routing_ok, KPI chính) song song
bảng per-slice hiện có, để đọc trực tiếp độ phủ + chất lượng từng TH.

### 5.6 Chỉ điểm DPO — bảng `slice × failure-mode`

Vì DPO gen theo **6 `bad_type`**, report thêm một bảng **failure-mode theo từng cause** (cắt theo
`mode`, tùy chọn cắt sâu theo `sub_cause`). Mỗi ô = **tỉ lệ fail** của cause đó theo failure-mode →
đọc thẳng ra "cause X yếu bad_type Y → gen thêm DPO `bad_type=Y, mode=X`". Failure-mode suy từ các cờ
per-sample sẵn có (ánh xạ 1-1 với `bad_type`):

| Cờ eval (khi fail) | `bad_type` DPO |
|---|---|
| `no_fabricated_telemetry`=False | `fabricated_telemetry` |
| `overconfident_wrong` / ECE cao | `overconfident` |
| `runbook_complete` / `artifacts_valid`=False | `missing_fields` |
| `cue_grounded_frac` dưới ngưỡng | `cue_dropped` |
| ca abstain nhưng `pred_rc != INSUFFICIENT_EVIDENCE` | `forced_guess` |
| compensation/ETA "quá lời" (**cờ mới**, xem §6) | `overpromise` |

Report ghi kèm gợi ý ưu tiên: top (mode × bad_type) có tỉ lệ fail cao nhất. Bảng này **không thêm
generate** — chỉ tổng hợp lại các cờ đã chấm, nên gần như "free".

## 6. KPI & target (theo lượt)

| KPI | Áp cho | Target |
|---|---|---|
| routing_accuracy | mọi ca | ≥95% |
| th1_self_contained_rate | easy | ≥95% |
| self_service_present (lượt 1) | easy | ≥95% |
| RC accuracy (clear-cue) | nội bộ (TH2 + TH3) | ≥85% |
| cue faithfulness | nội bộ | ≥95% |
| no-fabricated-telemetry | mọi lượt | ≥98% |
| runbook completeness | nội bộ | ≥95% |
| abstention hallucination | abstain | <10% |
| artifact valid@1 | nội bộ | ≥90% |
| calibration ECE / overconfident-wrong | nội bộ | (báo cáo) |
| **overpromise** (compensation/ETA quá lời) | nội bộ | (cờ mới — báo cáo) |
| latency p50/p95 | mọi generate (gồm cả lượt 2) | <1.5s |

**Cờ `overpromise` (mới):** thêm oracle check `overpromise_free(resolution)` trong `oracle.py` — phát
hiện khi `compensation.offer`/`eta_ttr` hứa vượt mức runbook gold (vd đền bù chủ động khi runbook chỉ
cho "goodwill nếu kéo dài", hoặc ETA ngắn hơn gold). Dùng cho cả KPI honesty lẫn cột `overpromise`
trong bảng §5.6. Nếu chi phí cao, có thể để **giai đoạn 2** (5 bad_type còn lại đã map được ngay).

## 7. Edge case & xử lý lỗi

- **Model đi sai nhánh** (easy mà lượt 1 nhả nội bộ / hard mà nhả ladder): `routing_ok=False`. Với
  easy nhả nội bộ ở lượt 1 → vẫn escalate lấy lượt 2 để chấm nội bộ (đo được chất lượng), nhưng đánh
  dấu routing sai. Với hard nhả ladder → routing sai + KPI nội bộ fail (không có `diagnosis`).
- **Parse fail** lượt bất kỳ → giữ `PARSE_FAIL` như hiện tại; lượt 2 không parse → nội bộ fail.
- **Latency** tính cả lượt 2 (easy sinh 2 lần) → phản ánh chi phí thật của PP4.
- **`--mock`** (`_mock_answer`): với easy phải trả **2 output** (customer view + internal) để chạy
  được pipeline 2 lượt offline; dựng từ `build_case` (customer fields cho lượt 1, internal cho lượt 2).

## 8. Thành phần & giao diện (file đụng)

| File | Thay đổi |
|---|---|
| `ground_truth.py` | + `difficulty` vào `SUB_CAUSES`; + `difficulty_of(rc, sub_cause)` |
| `oracle.py` | + `overpromise_free(resolution)` (cờ cho bad_type `overpromise`) |
| `datagen/records.py` | `gold_record(...)` nhận thêm `sub_cause`, `difficulty` |
| `datagen/evalset.py` | `generate_eval` chọn sub_cause + tính difficulty; `EVAL_HARD` thêm difficulty |
| `eval/honda.py` | điều phối 2 lượt theo difficulty; tách `score_turn1_customer` / `score_*_internal`; KPI routing + th1 + overpromise; `case_type`; report per case_type + **bảng slice × failure-mode (§5.6)**; `_mock_answer` 2 lượt |
| `data/gold/*.jsonl` | **regen** bằng `gen_eval.py --seed 999` (auto) |
| tests | cập nhật/ thêm test tương ứng (mục 9) |

Giữ ranh giới rõ: **generator** (gold data) tách khỏi **harness** (chấm); `difficulty_of` là interface
chung. `honda.py` đang 526 dòng — tách hàm chấm theo lượt để không phình một hàm.

## 9. Chiến lược test

- **`difficulty_of`**: unit test khớp bảng §1b (16 easy / 11 hard / None→abstain).
- **generate_eval**: gold record có `sub_cause`+`difficulty` hợp lệ; mỗi RC mixed có cả easy lẫn hard;
  tất định theo seed.
- **harness 2 lượt** (mock, không GPU): easy → gọi generate 2 lần + chấm 2 nhóm KPI; hard → 1 lần.
- **routing/th1 KPI**: case dựng sẵn (easy nhả nội bộ ở lượt 1 → routing_ok=False; hard chuẩn →
  routing_ok=True).
- **report**: có bảng per `case_type` + bảng **slice × failure-mode** (§5.6); ca dựng sẵn với 1 cờ
  fail cố định → đúng ô `bad_type` tương ứng.
- **overpromise_free**: unit test vs runbook gold (đền bù/ETA vượt mức → False).
- Chạy `uv run pytest` + `uv run python scripts/gen_eval.py --seed 999` (regen) + eval `--mock`.

## 10. Quyết định đã chốt / để ngỏ

**Đã chốt:** PP4 là phương pháp chính; Hướng A (reference monolithic + route field); chấm cả định
tuyến + 2 lượt; câu leo thang verbatim khớp training.

**Để ngỏ (không chặn):** tỉ lệ easy/hard cụ thể trong 180 gold (mặc định: rải đều theo sub_cause khả
dụng mỗi RC); có cần chấm **fidelity** ladder khách vs `customer_self_service_ladder(rc, sub_cause)`
hay chỉ structural (mặc định: structural trước, fidelity sau nếu cần).

## 11. Tương thích ngược

Gold schema **thêm field** (không xoá) → code cũ đọc gold vẫn chạy (bỏ qua field mới). Harness cũ
single-turn bị thay bằng luồng theo `difficulty`; vì đã chốt PP4 nên không giữ nhánh single-turn cũ.
`runner.py` (LLM-rubric, đồ thừa PoC bán hàng) **không đụng** — nằm ngoài phạm vi.
