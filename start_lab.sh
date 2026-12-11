#!/usr/bin/env bash
# TKU IM Docker Lab (S14) 一鍵背景啟動腳本
# 符合 STUDENT-GUIDE.md：前端監聽 0.0.0.0:3000、後端監聽 0.0.0.0:8000 (/api)

set -e
mkdir -p /workspace/logs

cd /workspace
if [ -f "requirements.txt" ]; then
  pip install -r requirements.txt
fi

nohup env HOST=0.0.0.0 API_PORT=8000 python3 api_server.py \
  > /workspace/logs/backend.log 2>&1 &

nohup python3 -m streamlit run app.py \
  --server.address=0.0.0.0 \
  --server.port=3000 \
  --server.headless=true \
  > /workspace/logs/frontend.log 2>&1 &

echo "已背景啟動：Frontend (:3000) 與 Backend API (:8000/api/health)"
echo "檢查監聽：ss -lntp | grep -E ':(3000|8000)\\b'"
