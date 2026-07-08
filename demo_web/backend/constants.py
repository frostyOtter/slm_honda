"""Hằng số + cấu hình env cho backend demo (tách khỏi Streamlit app.py cũ).

Giữ nguyên giá trị và ngữ nghĩa của các hằng số từng nằm trong `app.py`, để phiếu lỗi
(`outputs/demo/cases.jsonl`) và luồng phân loại KHÓ/DỄ (PP4) không đổi.
"""

from __future__ import annotations

import os
from pathlib import Path

#: Base model + adapter + chế độ nạp (đọc từ env, mặc định như app.py cũ).
BASE = os.environ.get("HONDA_BASE", "Qwen/Qwen3.5-9B")
ADAPTER = os.environ.get("HONDA_ADAPTER", "checkpoints/sft/best")
FOUR_BIT = os.environ.get("HONDA_4BIT", "true").strip().lower() not in ("false", "0", "no")
MAX_NEW_TOKENS = int(os.environ.get("HONDA_MAX_NEW_TOKENS", "640"))
CASE_LOG = Path(os.environ.get("HONDA_CASE_LOG", "outputs/demo/cases.jsonl"))
#: Ép DEMO mode (bỏ qua nạp model, chẩn đoán từ ground truth) — dùng khi không có GPU/adapter.
FORCE_DEMO = os.environ.get("HONDA_DEMO", "false").strip().lower() in ("true", "1", "yes")

#: Engine chạy model: "auto" (vLLM nếu cài được, fallback transformers/PEFT), "vllm", "transformers".
ENGINE = os.environ.get("HONDA_ENGINE", "auto").strip().lower()
VLLM_GPU_MEM_UTIL = float(os.environ.get("HONDA_VLLM_GPU_MEM_UTIL", "0.85"))
VLLM_MAX_MODEL_LEN = int(os.environ.get("HONDA_VLLM_MAX_MODEL_LEN", "4096"))

#: DEMO mode (HONDA_DEMO=true, trả lời từ ground truth) sinh xong tức thì — không giống model
#: thật đang generate. Giả lập độ trễ "đang gõ" khi stream cho tự nhiên hơn.
DEMO_CHUNK_CHARS = int(os.environ.get("HONDA_DEMO_CHUNK_CHARS", "12"))
DEMO_CHUNK_DELAY_S = float(os.environ.get("HONDA_DEMO_CHUNK_DELAY_MS", "30")) / 1000

#: Nhãn thân thiện cho khách — tên RC kỹ thuật → mô tả dễ hiểu (UI tiếng Anh).
RC_LABEL = {
    "TCU_OFFLINE": "Your vehicle is offline (TCU offline)",
    "ENTITLEMENT_CACHE_STALE": "The app is showing stale data (cache not refreshed)",
    "ELIGIBILITY_RULE_CONFLICT": "Plan / region eligibility conflict",
    "INSUFFICIENT_EVIDENCE": "Not enough information to conclude",
}

#: Câu chào trợ lý gửi khi khách bắt đầu hội thoại.
GREETING = (
    "Hi 👋 I'm the Honda support assistant — I help with service plans, "
    "connectivity, and entitlements on Honda Pay/App. "
    "Tell me what issue you're running into!"
)

#: Phân loại KHÓ/DỄ (PP4) theo RC — quyết định luồng tự xử lý (card) hay chuyển nội bộ (handoff).
RC_DIFFICULTY: dict[str, str] = {
    "TCU_OFFLINE": "easy",
    "ENTITLEMENT_CACHE_STALE": "easy",
    "ELIGIBILITY_RULE_CONFLICT": "hard",
}
