#!/usr/bin/env bash
set -euo pipefail
MODE=ui PORT="${UI_PORT:-8081}" COMFY_PORT="${COMFY_PORT:-8188}" ./run.sh
