#!/usr/bin/env bash
set -euo pipefail
IMAGE="${IMAGE:-product/workflow-worker-wd261202:v0.1-wd261202}"
MODE="${MODE:-worker}"
PORT="${PORT:-8080}"
COMFY_PORT="${COMFY_PORT:-8188}"
MODELS_DIR="${MODELS_DIR:-$(pwd)/.models}"
INPUT_DIR="${INPUT_DIR:-$(pwd)/input}"
OUTPUT_DIR="${OUTPUT_DIR:-$(pwd)/output}"
mkdir -p "$MODELS_DIR" "$INPUT_DIR" "$OUTPUT_DIR"
exec docker run --rm --gpus all \
  -p "${PORT}:8080" -p "${COMFY_PORT}:8188" \
  -e MODE="$MODE" \
  -e WORKFLOW_BUNDLE_LOCAL_DIR=/opt/bundle \
  -e WORKFLOW_ID='_legacy_V7WF_01_出图_Flux2_9B' \
  -e WORKFLOW_VERSION='1.0.0' \
  -e JOB_TOKEN_HMAC_SECRET="${JOB_TOKEN_HMAC_SECRET:-dev-secret}" \
  -e DATABASE_URL=sqlite+aiosqlite:////var/lib/worker/worker.db \
  -e MODEL_CACHE_DIR=/models \
  -e WEIGHTS_ROOT=/models \
  -v "$(pwd):/opt/bundle:ro" \
  -v "$MODELS_DIR:/models" \
  -v "$INPUT_DIR:/input" \
  -v "$OUTPUT_DIR:/output" \
  "$IMAGE" "$MODE"
