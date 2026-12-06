#!/usr/bin/env bash
# Serve the kiosk demo. Models load once at startup (~15 s), then each turn is fast.
#   ./serve.sh            -> http://127.0.0.1:8099
#   ./serve.sh --tunnel   -> also open a cloudflared quick tunnel and print the URL
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8099}"
TUNNEL=0
for a in "$@"; do [[ "$a" == "--tunnel" ]] && TUNNEL=1; done

if [[ $TUNNEL -eq 1 ]]; then
  if ! command -v cloudflared >/dev/null 2>&1; then
    echo "cloudflared not found; install it first" >&2
    exit 1
  fi
  cloudflared tunnel --url "http://localhost:${PORT}" > /tmp/kiosk_tunnel.log 2>&1 &
  TUNNEL_PID=$!
  trap 'kill ${TUNNEL_PID} 2>/dev/null || true' EXIT
  for _ in $(seq 1 30); do
    url=$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' /tmp/kiosk_tunnel.log | head -1 || true)
    if [[ -n "${url:-}" ]]; then
      echo "public URL: ${url}"
      break
    fi
    sleep 1
  done
fi

echo "serving on http://127.0.0.1:${PORT}"
exec .venv/bin/python -m uvicorn web.app:app --host 127.0.0.1 --port "${PORT}"
