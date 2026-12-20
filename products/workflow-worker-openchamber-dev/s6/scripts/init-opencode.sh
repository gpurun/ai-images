#!/usr/bin/env bash
set -euo pipefail

mkdir -p "${OPENCHAMBER_DATA_DIR:-/var/lib/openchamber}" /root/.config/opencode /root/.local/share/opencode
# Place for MCP/skills templates; do not overwrite user-mounted config.
if [ -d /opt/openchamber/skills ] && [ ! -e /root/.config/opencode/skills ]; then
  mkdir -p /root/.config/opencode
  ln -sfn /opt/openchamber/skills /root/.config/opencode/skills || true
fi
echo "[init-opencode] ok"
