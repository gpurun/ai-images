#!/usr/bin/env bash
set -euo pipefail

mkdir -p \
  "${OPENCHAMBER_WORKSPACE_DIR:-/workspace}" \
  "${WEIGHTS_ROOT:-/models}" \
  "${MODEL_CACHE_DIR:-/var/lib/worker/models}" \
  "${WORKFLOW_BUNDLE_CACHE_DIR:-/var/lib/worker/bundles}" \
  "${OPENCHAMBER_DATA_DIR:-/var/lib/openchamber}" \
  /output /input

# Reuse workflow-worker model/link layout
COMFY_DIR="${COMFY_DIR:-/opt/ComfyUI}"
WEIGHTS_ROOT="${WEIGHTS_ROOT:-/models}"
for sub in diffusion_models text_encoders vae checkpoints clip clip_vision loras controlnet embeddings upscale_models; do
  mkdir -p "${WEIGHTS_ROOT}/${sub}" "${COMFY_DIR}/models/${sub}"
  target="${COMFY_DIR}/models/${sub}"
  if [ ! -L "${target}" ]; then
    rm -rf "${target}" 2>/dev/null || true
    ln -sfn "${WEIGHTS_ROOT}/${sub}" "${target}"
  else
    ln -sfn "${WEIGHTS_ROOT}/${sub}" "${target}"
  fi
done
mkdir -p /output /input
rm -rf "${COMFY_DIR}/output" "${COMFY_DIR}/input" 2>/dev/null || true
ln -sfn /output "${COMFY_DIR}/output"
ln -sfn /input "${COMFY_DIR}/input"

echo "[init-dirs] ok"
