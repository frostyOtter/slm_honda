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

#: Nhãn thân thiện cho khách — tên RC kỹ thuật → mô tả dễ hiểu (UI tiếng Anh).
RC_LABEL = {
    "TCU_OFFLINE": "Your vehicle is offline (TCU offline)",
    "ENTITLEMENT_CACHE_STALE": "The app is showing stale data (cache not refreshed)",
    "ELIGIBILITY_RULE_CONFLICT": "Plan / region eligibility conflict",
    "INSUFFICIENT_EVIDENCE": "Not enough information to conclude",
}

#: Câu chào trợ lý gửi khi khách bắt đầu hội thoại.
GREETING = (
    "Hi 👋 I'm the **Honda support assistant** — I help with service plans, "
    "connectivity, and entitlements on Honda Pay/App. "
    "Tell me what issue you're running into!"
)

# ---------------------------------------------------------------------------
# MOCK phân loại KHÓ/DỄ (PP4). Adapter hiện tại CHƯA xuất sub_cause/difficulty —
# ở đây bịa để dựng giao diện; sau khi train lại model sẽ tự xuất.
# ---------------------------------------------------------------------------
SUBCAUSE_DIFFICULTY: dict[str, dict[str, list[str]]] = {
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
_SUBCAUSE_CUES: list[tuple[str, str, list[str]]] = [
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
