#!/bin/sh
set -e

if [ -d /workspace ]; then
  mkdir -p /workspace/data
  chmod 755 /workspace 2>/dev/null || true

  if [ ! -L /app/data ]; then
    if [ -d /app/data ]; then
      cp -an /app/data/. /workspace/data/ 2>/dev/null || true
    fi
    rm -rf /app/data
    ln -s /workspace/data /app/data
  fi
fi

exec python -m streamlit run /app/price_copilot.py \
  --server.port=8501 \
  --server.address=0.0.0.0 \
  --server.headless=true \
  --server.enableCORS=false \
  --server.enableXsrfProtection=false
