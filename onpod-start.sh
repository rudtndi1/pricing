#!/bin/sh
set -e
if [ -d /workspace ]; then
  chmod 755 /workspace 2>/dev/null || true
  if [ ! -L "/app/data" ]; then
    mkdir -p "/workspace/data"
    if [ -e "/app/data" ] && [ ! -e "/workspace/data" ]; then
      mv "/app/data" "/workspace/data"
    fi
    rm -rf "/app/data" 2>/dev/null || true
    ln -sfn "/workspace/data" "/app/data"
  fi
fi
exec streamlit run price_copilot.py --server.port 8501 --server.address 0.0.0.0
