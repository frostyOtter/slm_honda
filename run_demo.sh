#!/usr/bin/env bash
# Chạy Honda Entitlement Resolver demo (SLM vs RAG) trên localhost.
#   cd /root/slm-honda && ./run_demo.sh
# Truy cập:  http://localhost:18100   (trên chính máy này)
# Từ ngoài:  qua Caddy edge kèm token (xem cuối script in ra), hoặc SSH port-forward.
set -euo pipefail
cd "$(dirname "$0")"

# --- Model / adapter ---
export HF_HOME=/root/.cache/huggingface          # base Qwen3.5-9B đã cache ở overlay (KHÔNG dùng /workspace, volume đầy)
export HONDA_BASE=Qwen/Qwen3.5-9B                 # base model
export HONDA_ADAPTER=checkpoints/sft-qwen-sml/best  # LoRA adapter đã tải (đổi 'best' -> 'last' nếu muốn)
export HONDA_4BIT=false                           # bf16 trên RTX 5090 (~18GB VRAM); merge LoRA -> ~38 tok/s
export HONDA_MAX_NEW_TOKENS=1792                  # đủ cho gói đầy đủ (~1350 tok); 640 mặc định sẽ bị cắt -> parse fail

# --- Chặn lỗi 'Thread creation failed' (cgroup PID cap = 1024) ---
export OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 RAYON_NUM_THREADS=4
export TOKENIZERS_PARALLELISM=false

# Cần HF_TOKEN nếu base chưa cache (tải lần đầu). Đã cache rồi thì bỏ qua.
# Đặt token qua biến môi trường hoặc ${WORKSPACE}/.env — KHÔNG hardcode vào file này.
: "${HF_TOKEN:=}"

PORT="${1:-18100}"
echo ">> Demo: http://localhost:${PORT}   (lần Diagnose đầu +~15s nạp/merge model; sau đó ~35s/câu)"

exec uv run streamlit run app.py \
  --server.address 127.0.0.1 --server.port "${PORT}" \
  --server.headless true --browser.gatherUsageStats false
