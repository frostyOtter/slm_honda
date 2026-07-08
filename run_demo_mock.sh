#!/usr/bin/env bash
# Chạy demo ở chế độ MOCK (HONDA_DEMO=true) — trả lời trực tiếp từ ground_truth.py, KHÔNG nạp
# model/GPU. Dùng khi cần demo ổn định, tức thì, luôn đúng RC (không phụ thuộc GPU/model thật) —
# ví dụ demo cho khách xem UI/luồng PP4, hoặc khi model/engine đang có vấn đề.
#   cd /workspace/slm_honda && ./run_demo_mock.sh [WEB_PORT]
# Truy cập:  http://localhost:18100
#
# Vẫn "trung thực" theo nghĩa của dự án: câu trả lời lấy nguyên từ ground_truth.py (cue → RC →
# runbook đúng theo tài liệu), không phải model đoán bừa. Có thêm độ trễ giả lập (xem
# demo_web/backend/constants.py: DEMO_CHUNK_CHARS/DEMO_CHUNK_DELAY_S) để phần chat khách hàng
# hiện chữ tuần tự như đang gõ, thay vì trả lời tức khắc trông giả.
set -euo pipefail
cd "$(dirname "$0")"

export HONDA_DEMO=true

# --- Chặn lỗi 'Thread creation failed' (cgroup PID cap = 1024) ---
export OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 RAYON_NUM_THREADS=4
export TOKENIZERS_PARALLELISM=false

API_PORT="${API_PORT:-17071}"
WEB_PORT="${1:-18100}"

# --- Backend FastAPI (HONDA_DEMO=true -> bỏ qua hoàn toàn việc nạp vLLM/transformers) ---
.venv/bin/uvicorn demo_web.backend.app:app --host 127.0.0.1 --port "${API_PORT}" --log-level warning &
API_PID=$!
trap 'kill ${API_PID} 2>/dev/null || true' EXIT

# --- Frontend Next.js ---
# shellcheck disable=SC1091
. /opt/nvm/nvm.sh
cd demo_web/frontend
[ -d node_modules ] || npm install
[ -d .next ] || npm run build

# Backend mock không nạp model nên sẵn sàng gần như ngay lập tức — vẫn chờ ngắn cho chắc.
for _ in $(seq 1 30); do
  curl -sf "http://127.0.0.1:${API_PORT}/api/config" >/dev/null 2>&1 && break
  sleep 1
done

echo ">> Demo MOCK (local): http://localhost:${WEB_PORT}   (HONDA_DEMO=true — trả lời từ ground truth, có độ trễ giả lập)"
if [ "${WEB_PORT}" = "18100" ] && [ -n "${PUBLIC_IPADDR:-}" ] && [ -n "${VAST_TCP_PORT_10100:-}" ]; then
  echo ">> Demo (external, Vast.ai): http://${PUBLIC_IPADDR}:${VAST_TCP_PORT_10100}/?token=${OPEN_BUTTON_TOKEN:-<token>}"
fi
BACKEND_URL="http://127.0.0.1:${API_PORT}" exec npm run start -- -p "${WEB_PORT}"
