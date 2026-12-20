#!/usr/bin/env bash
set -euo pipefail

if [ "${ENABLE_COMFYUI:-1}" != "1" ]; then
  echo "[wait-comfyui] ENABLE_COMFYUI!=1, skip"
  exit 0
fi

host="${COMFYUI_LISTEN_HOST:-127.0.0.1}"
port="${COMFYUI_PORT:-8188}"
deadline=$((SECONDS + ${COMFY_READY_TIMEOUT_SECONDS:-180}))
echo "[wait-comfyui] waiting for http://${host}:${port}/system_stats"
while (( SECONDS < deadline )); do
  if curl -fsS "http://${host}:${port}/system_stats" >/dev/null 2>&1; then
    echo "[wait-comfyui] ready"
    exit 0
  fi
  sleep 1
done
echo "[wait-comfyui] timeout" >&2
exit 1
