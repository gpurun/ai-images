#!/usr/bin/env bash
# Build workflow-worker image with models baked in for:
#   - minimax-h3-first-last-frame
#   - video-upscale-4x
#
# The image starts ComfyUI + workflow-worker and bootstraps the bound workflows
# on startup (WORKFLOW_IDS is baked into the image).
#
# Usage:
#   ./scripts/build-minimax-h3-first-last-upscale.sh
#
# Optional env:
#   IMAGE_NAME=minimax-h3-first-last-upscale
#   IMAGE_TAG=local
#   IMAGE_REGISTRY=ghcr.io/gpurun/product   (optional)
#   BASE_IMAGE=engine/comfyui:v0.49.0-torch2.8
#   PLATFORM=linux/amd64                     (optional, for buildx)
#   MODEL_ASSET_DIR=products/workflow-worker-wd261202/model-assets/h3-first-last-upscale
#   DOWNLOAD_MODELS=auto                     (auto|always|never)
#   HF_TOKEN=...                             (optional, for gated HF downloads)
#   DOCKER_BUILD_EXTRA_ARGS="--no-cache"     (optional)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

IMAGE_NAME="${IMAGE_NAME:-minimax-h3-first-last-upscale}"
IMAGE_TAG="${IMAGE_TAG:-local}"
IMAGE_REGISTRY="${IMAGE_REGISTRY:-}"
BASE_IMAGE="${BASE_IMAGE:-engine/comfyui:v0.49.0-torch2.8}"
PLATFORM="${PLATFORM:-}"
MODEL_ASSET_DIR="${MODEL_ASSET_DIR:-products/workflow-worker-wd261202/model-assets/h3-first-last-upscale}"
DOWNLOAD_MODELS="${DOWNLOAD_MODELS:-auto}"
DOCKER_BUILD_EXTRA_ARGS="${DOCKER_BUILD_EXTRA_ARGS:-}"
DOCKERFILE="products/workflow-worker-wd261202/Dockerfile.minimax-h3-first-last-frame-upscale"

if [[ -n "${IMAGE_REGISTRY}" ]]; then
  FULL_TAG="${IMAGE_REGISTRY}/${IMAGE_NAME}:${IMAGE_TAG}"
else
  FULL_TAG="${IMAGE_NAME}:${IMAGE_TAG}"
fi

log() { printf '\n==> %s\n' "$*"; }
warn() { printf '\n[warn] %s\n' "$*" >&2; }
die() { printf '\n[error] %s\n' "$*" >&2; exit 1; }

need_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "missing required command: $1"
}

need_cmd docker

log "Build config"
echo "  repo:        ${REPO_ROOT}"
echo "  dockerfile:  ${DOCKERFILE}"
echo "  base image:  ${BASE_IMAGE}"
echo "  image:       ${FULL_TAG}"
echo "  model dir:   ${MODEL_ASSET_DIR}"
echo "  platform:    ${PLATFORM:-<default>}"
echo "  dl models:   ${DOWNLOAD_MODELS}"

[[ -f "${DOCKERFILE}" ]] || die "Dockerfile not found: ${DOCKERFILE}"

# Model specs: <target_rel_path>|<hf_repo>|<hf_path>
MODEL_SPECS=(
  "diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors|Comfy-Org/MiniMax-H3|diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors"
  "vae/minimax_h3_video_vae_fp16.safetensors|Comfy-Org/MiniMax-H3|vae/minimax_h3_video_vae_fp16.safetensors"
  "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors|Comfy-Org/MiniMax-H3|text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
  "upscale_models/4x-UltraSharp.pth|Kim2091/UltraSharp|4x-UltraSharp.pth"
)

missing=()
for spec in "${MODEL_SPECS[@]}"; do
  IFS='|' read -r rel _repo _path <<<"${spec}"
  dest="${MODEL_ASSET_DIR}/${rel}"
  if [[ ! -s "${dest}" ]]; then
    missing+=("${rel}")
  fi
done

download_one() {
  local rel="$1" repo="$2" path="$3"
  local dest="${MODEL_ASSET_DIR}/${rel}"
  mkdir -p "$(dirname "${dest}")"
  log "Downloading ${rel}"
  echo "  from: hf://${repo}/${path}"
  echo "  to:   ${dest}"

  if command -v huggingface-cli >/dev/null 2>&1; then
    local tmpdir
    tmpdir="$(mktemp -d)"
    huggingface-cli download "${repo}" "${path}" --local-dir "${tmpdir}" --local-dir-use-symlinks False
    mv -f "${tmpdir}/${path}" "${dest}"
    rm -rf "${tmpdir}"
    return 0
  fi

  if command -v hf >/dev/null 2>&1; then
    local tmpdir
    tmpdir="$(mktemp -d)"
    hf download "${repo}" "${path}" --local-dir "${tmpdir}"
    mv -f "${tmpdir}/${path}" "${dest}"
    rm -rf "${tmpdir}"
    return 0
  fi

  if command -v python3 >/dev/null 2>&1; then
    python3 - "${repo}" "${path}" "${dest}" <<'PY'
import os, sys
repo, path, dest = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    from huggingface_hub import hf_hub_download
except Exception as e:
    raise SystemExit(f"huggingface_hub not available: {e}")
token = os.environ.get("HF_TOKEN") or None
got = hf_hub_download(repo_id=repo, filename=path, token=token, local_dir=None)
import shutil
shutil.copy2(got, dest)
print(got)
PY
    return 0
  fi

  die "No downloader found. Install huggingface_hub (pip install huggingface_hub) or huggingface-cli."
}

if (( ${#missing[@]} > 0 )); then
  log "Missing model assets (${#missing[@]})"
  for m in "${missing[@]}"; do echo "  - ${m}"; done
  case "${DOWNLOAD_MODELS}" in
    never)
      die "Models missing and DOWNLOAD_MODELS=never"
      ;;
    auto|always)
      ;;
    *)
      die "Invalid DOWNLOAD_MODELS=${DOWNLOAD_MODELS} (use auto|always|never)"
      ;;
  esac
  for spec in "${MODEL_SPECS[@]}"; do
    IFS='|' read -r rel repo path <<<"${spec}"
    dest="${MODEL_ASSET_DIR}/${rel}"
    if [[ ! -s "${dest}" ]]; then
      download_one "${rel}" "${repo}" "${path}"
    fi
  done
else
  log "All model assets present"
fi

log "Model asset sizes"
for spec in "${MODEL_SPECS[@]}"; do
  IFS='|' read -r rel _repo _path <<<"${spec}"
  dest="${MODEL_ASSET_DIR}/${rel}"
  if [[ -f "${dest}" ]]; then
    ls -lh "${dest}" | awk '{print "  " $5 "  " $NF}'
  fi
done

if ! docker image inspect "${BASE_IMAGE}" >/dev/null 2>&1; then
  warn "Base image not found locally: ${BASE_IMAGE}"
  warn "Build will try to pull/resolve it. If it is a local engine tag, build it first:"
  warn "  ./scripts/build.sh base && ./scripts/build.sh engine"
fi

log "Docker build (progress=plain)"
set -x
if docker buildx version >/dev/null 2>&1; then
  BUILD_CMD=(docker buildx build --load --progress=plain -f "${DOCKERFILE}" -t "${FULL_TAG}" --build-arg "BASE_IMAGE=${BASE_IMAGE}")
  if [[ -n "${PLATFORM}" ]]; then
    BUILD_CMD+=(--platform "${PLATFORM}")
  fi
  if [[ -n "${DOCKER_BUILD_EXTRA_ARGS}" ]]; then
    # shellcheck disable=SC2206
    EXTRA=( ${DOCKER_BUILD_EXTRA_ARGS} )
    BUILD_CMD+=("${EXTRA[@]}")
  fi
  BUILD_CMD+=(.)
  "${BUILD_CMD[@]}"
else
  BUILD_CMD=(docker build --progress=plain -f "${DOCKERFILE}" -t "${FULL_TAG}" --build-arg "BASE_IMAGE=${BASE_IMAGE}")
  if [[ -n "${DOCKER_BUILD_EXTRA_ARGS}" ]]; then
    # shellcheck disable=SC2206
    EXTRA=( ${DOCKER_BUILD_EXTRA_ARGS} )
    BUILD_CMD+=("${EXTRA[@]}")
  fi
  BUILD_CMD+=(.)
  "${BUILD_CMD[@]}"
fi
set +x

log "Done"
echo "Built image: ${FULL_TAG}"
echo
echo "Run (GPU host):"
echo "  docker run --rm --gpus all -p 8080:8080 -p 8188:8188 ${FULL_TAG}"
echo
echo "The image includes baked models and bootstraps workflows on startup:"
echo "  - minimax-h3-first-last-frame"
echo "  - video-upscale-4x"
