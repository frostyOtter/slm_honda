#!/usr/bin/env bash
# Chạy Honda Entitlement Resolver demo (Next.js + FastAPI) trên localhost.
#   cd /workspace/slm_honda && ./run_demo.sh [WEB_PORT]
# Truy cập:  http://localhost:18100   (trên chính máy này)
# Từ ngoài:  qua Caddy edge kèm token, hoặc SSH port-forward.
#
# Kiến trúc: frontend Next.js (cổng WEB_PORT) proxy /api/* → FastAPI (127.0.0.1:API_PORT).
# Chỉ frontend cần expose; backend + model nằm trên localhost.
set -euo pipefail
cd "$(dirname "$0")"


export HF_HOME="${HF_HOME:-/root/.cache/huggingface}"   # base Qwen3.5-9B cache ở overlay (KHÔNG /workspace)
export HONDA_BASE="${HONDA_BASE:-Qwen/Qwen3.5-9B}"
export HONDA_ADAPTER="${HONDA_ADAPTER:-checkpoints/sft-qwen-sml/best}"  # LoRA adapter (đổi -> 'last' nếu muốn)
export HONDA_4BIT="${HONDA_4BIT:-false}"                 # bf16 trên RTX 5090 (~18GB VRAM); merge LoRA -> ~38 tok/s
export HONDA_MAX_NEW_TOKENS="${HONDA_MAX_NEW_TOKENS:-1792}"  # đủ gói đầy đủ (~1350 tok); 640 sẽ bị cắt -> parse fail

# --- Chặn lỗi 'Thread creation failed' (cgroup PID cap = 1024) ---
export OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 RAYON_NUM_THREADS=4
export TOKENIZERS_PARALLELISM=false

# Cần HF_TOKEN nếu base chưa cache (tải lần đầu). Đặt qua env hoặc ${WORKSPACE}/.env — KHÔNG hardcode.
: "${HF_TOKEN:=}"

API_PORT="${API_PORT:-17071}"
WEB_PORT="${1:-18100}"

# --- Backend FastAPI ---
# Engine: HONDA_ENGINE=auto (default) dùng vLLM nếu cài được (nhanh hơn, streaming từng
# token thật) — nạp EAGER lúc FastAPI startup (AsyncLLMEngine cần gắn vào event loop lúc
# khởi tạo, không lazy được), nên uvicorn sẽ KHÔNG nhận request nào cho tới khi model nạp
# xong (~1-3 phút tuỳ cache torch.compile đã ấm chưa). Nếu vLLM không cài/lỗi, rơi về
# transformers/PEFT cũ (lazy, nạp ở lần /diagnose đầu — HONDA_4BIT chỉ áp dụng ở đường này).
# Gọi thẳng .venv/bin/uvicorn (không qua `uv run`): `uv run` thử build lại package
# trước mỗi lần chạy và có thể fail vì TLS khi resolve build-deps (hatchling) từ PyPI
# nếu mạng chặn — venv đã cài đủ deps rồi nên không cần bước build đó.
.venv/bin/uvicorn demo_web.backend.app:app --host 127.0.0.1 --port "${API_PORT}" --log-level warning &
API_PID=$!
trap 'kill ${API_PID} 2>/dev/null || true' EXIT

# --- Frontend Next.js ---
# shellcheck disable=SC1091
. /opt/nvm/nvm.sh
cd demo_web/frontend
[ -d node_modules ] || npm install
[ -d .next ] || npm run build        # next.config giới hạn 1 worker (cgroup PID cap)

# Chờ backend sẵn sàng trước khi công bố URL — với engine vLLM (eager load), lần đầu request
# sẽ treo tới khi model nạp xong nếu không chờ ở đây (frontend không tự retry api.config()).
echo ">> Waiting for backend (model load) on :${API_PORT}..."
for _ in $(seq 1 180); do
  curl -sf "http://127.0.0.1:${API_PORT}/api/config" >/dev/null 2>&1 && break
  sleep 2
done

echo ">> Demo (local): http://localhost:${WEB_PORT}   (DEMO mode trả lời tức thì; SLM mode xem log backend để biết engine đang dùng)"
if [ "${WEB_PORT}" = "18100" ] && [ -n "${PUBLIC_IPADDR:-}" ] && [ -n "${VAST_TCP_PORT_10100:-}" ]; then
  echo ">> Demo (external, Vast.ai): http://${PUBLIC_IPADDR}:${VAST_TCP_PORT_10100}/?token=${OPEN_BUTTON_TOKEN:-<token>}"
fi
BACKEND_URL="http://127.0.0.1:${API_PORT}" exec npm run start -- -p "${WEB_PORT}"
