#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  cp .env.example .env
fi
action="${1:-up}"
case "$action" in
  up) docker compose --env-file .env up -d ;;
  down) docker compose --env-file .env down ;;
  logs) docker compose --env-file .env logs -f ;;
  pull) docker compose pull ;;
  *) echo "usage: $0 {up|down|logs|pull}" >&2; exit 1 ;;
esac
