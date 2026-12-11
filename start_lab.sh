#!/usr/bin/env bash
# TKU IM Docker Lab (S14) 一鍵背景啟動腳本
# 符合 STUDENT-GUIDE.md：前端監聽 0.0.0.0:3000、後端監聽 0.0.0.0:8000 (/api)

set -e
mkdir -p /workspace/logs
cd /workspace

export PATH="$HOME/.local/bin:$PATH"
PY_BIN="/workspace/.venv/bin/python"
if [ ! -x "$PY_BIN" ]; then
  PY_BIN="$(command -v python3)"
fi

pkill -f "streamlit run" || true
pkill -f "api_server.py" || true

nohup env HOST=0.0.0.0 API_PORT=8000 "$PY_BIN" /workspace/api_server.py \
  > /workspace/logs/backend.log 2>&1 &

nohup "$PY_BIN" -m streamlit run /workspace/app.py \
  --server.address=0.0.0.0 \
  --server.port=3000 \
  --server.headless=true \
  > /workspace/logs/frontend.log 2>&1 &

echo "已背景啟動：Frontend (:3000) 與 Backend API (:8000/api/health)"
echo "檢查監聽：ss -lntp | grep -E ':(3000|8000)\\b'"
