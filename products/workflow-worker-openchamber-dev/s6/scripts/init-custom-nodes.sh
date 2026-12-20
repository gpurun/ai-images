#!/usr/bin/env bash
set -euo pipefail

ARCHIVE="${CUSTOM_NODES_ARCHIVE:-/opt/comfyui-assets/custom_nodes.tar.zst}"
TARGET_DIR="${CUSTOM_NODES_DIR:-/opt/ComfyUI/custom_nodes}"
MARKER_NAME=".bundle-version"
BUNDLE_VERSION="${CUSTOM_NODES_BUNDLE_VERSION:-$(sha256sum "$ARCHIVE" 2>/dev/null | awk '{print $1}' || echo unknown)}"

if [ "${ENABLE_COMFYUI:-1}" != "1" ]; then
  echo "[init-custom-nodes] ENABLE_COMFYUI!=1, skip"
  exit 0
fi

if [ ! -f "$ARCHIVE" ]; then
  echo "[init-custom-nodes] archive not found: $ARCHIVE" >&2
  exit 1
fi

mkdir -p "$TARGET_DIR"
if [ -f "$TARGET_DIR/$MARKER_NAME" ] && grep -qxF "$BUNDLE_VERSION" "$TARGET_DIR/$MARKER_NAME"; then
  echo "[init-custom-nodes] already up-to-date ($BUNDLE_VERSION)"
  exit 0
fi

tmpdir="$(mktemp -d /tmp/custom-nodes.XXXXXX)"
cleanup() { rm -rf "$tmpdir"; }
trap cleanup EXIT

echo "[init-custom-nodes] extracting $ARCHIVE"
case "$ARCHIVE" in
  *.tar.zst|*.tzst) tar --zstd -xf "$ARCHIVE" -C "$tmpdir" ;;
  *.tar.gz|*.tgz) tar -xzf "$ARCHIVE" -C "$tmpdir" ;;
  *.tar) tar -xf "$ARCHIVE" -C "$tmpdir" ;;
  *) echo "[init-custom-nodes] unsupported archive: $ARCHIVE" >&2; exit 1 ;;
esac

if [ ! -d "$tmpdir/custom_nodes" ]; then
  echo "[init-custom-nodes] archive must contain top-level custom_nodes/" >&2
  exit 1
fi

# Replace contents atomically-ish: clear target then move in.
find "$TARGET_DIR" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
cp -a "$tmpdir/custom_nodes/." "$TARGET_DIR/"
printf '%s\n' "$BUNDLE_VERSION" > "$TARGET_DIR/$MARKER_NAME"
echo "[init-custom-nodes] installed version $BUNDLE_VERSION"
