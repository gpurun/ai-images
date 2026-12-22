#!/usr/bin/env bash
# product-worker / workflow-worker entrypoint
# Default: start ComfyUI in background, wait until ready, then start Worker API.
set -euo pipefail

MODE="${1:-worker}"
shift || true

HOST="${HOST:-0.0.0.0}"
COMFY_HOST="${COMFYUI_LISTEN_HOST:-127.0.0.1}"
COMFY_PORT="${COMFYUI_PORT:-8188}"
WORKER_PORT="${WORKER_API_PORT:-8080}"
COMFY_DIR="${COMFY_DIR:-/opt/ComfyUI}"
WEIGHTS_ROOT="${WEIGHTS_ROOT:-/models}"
MODEL_CACHE_DIR="${MODEL_CACHE_DIR:-/var/lib/worker/models}"
WORKFLOW_BUNDLE_CACHE_DIR="${WORKFLOW_BUNDLE_CACHE_DIR:-/var/lib/worker/bundles}"

mkdir -p "${WEIGHTS_ROOT}" "${MODEL_CACHE_DIR}" "${WORKFLOW_BUNDLE_CACHE_DIR}" /output /input

link_models() {
  local sub
  for sub in diffusion_models text_encoders vae checkpoints clip clip_vision \
             loras controlnet embeddings upscale_models; do
    mkdir -p "${WEIGHTS_ROOT}/${sub}"
    local target="${COMFY_DIR}/models/${sub}"
    if [[ -L "${target}" ]]; then
      ln -sfn "${WEIGHTS_ROOT}/${sub}" "${target}"
    elif [[ -d "${target}" ]]; then
      rm -rf "${target}"
      ln -sfn "${WEIGHTS_ROOT}/${sub}" "${target}"
    else
      ln -sfn "${WEIGHTS_ROOT}/${sub}" "${target}"
    fi
  done
  rm -rf "${COMFY_DIR}/output" 2>/dev/null || true
  ln -sfn /output "${COMFY_DIR}/output"
  rm -rf "${COMFY_DIR}/input" 2>/dev/null || true
  ln -sfn /input "${COMFY_DIR}/input"
}

wait_comfy() {
  local deadline=$(( SECONDS + ${COMFY_READY_TIMEOUT_SECONDS:-120} ))
  echo "==> waiting for ComfyUI on ${COMFY_HOST}:${COMFY_PORT}"
  while (( SECONDS < deadline )); do
    if python - <<'PY'
import os, urllib.request
host = os.environ.get("COMFYUI_LISTEN_HOST", "127.0.0.1")
port = os.environ.get("COMFYUI_PORT", "8188")
try:
    urllib.request.urlopen(f"http://{host}:{port}/system_stats", timeout=2)
    raise SystemExit(0)
except Exception:
    raise SystemExit(1)
PY
    then
      echo "==> ComfyUI ready"
      return 0
    fi
    sleep 1
  done
  echo "ERROR: ComfyUI did not become ready in time" >&2
  return 1
}

start_comfy_bg() {
  echo "==> starting ComfyUI (background) on ${COMFY_HOST}:${COMFY_PORT}"
  (
    cd "${COMFY_DIR}"
    exec python main.py --listen "${COMFY_HOST}" --port "${COMFY_PORT}"
  ) &
  echo $! > /tmp/comfyui.pid
}

export COMFYUI_LISTEN_HOST="${COMFY_HOST}"
export COMFYUI_PORT="${COMFY_PORT}"
link_models

bootstrap_bound_workflow_if_needed() {
  if [[ -z "${WORKFLOW_ID:-}" ]]; then
    return 0
  fi
  export PYTHONPATH="/opt/worker:${PYTHONPATH:-}"
  echo "==> bootstrapping bound workflow ${WORKFLOW_ID}@${WORKFLOW_VERSION:-1.0.0}"
  python -m worker.bootstrap_template
}

case "${MODE}" in
  worker)
    bootstrap_bound_workflow_if_needed
    start_comfy_bg
    wait_comfy
    export PYTHONPATH="/opt/worker:${PYTHONPATH:-}"
    echo "==> starting Worker API on ${HOST}:${WORKER_PORT}"
    exec python -m worker.main
    ;;
  serve|ui)
    bootstrap_bound_workflow_if_needed
    cd "${COMFY_DIR}"
    exec python main.py --listen "${HOST}" --port "${COMFY_PORT}" "$@"
    ;;
  bash|sh)
    exec /bin/bash "$@"
    ;;
  *)
    exec "${MODE}" "$@"
    ;;
esac
