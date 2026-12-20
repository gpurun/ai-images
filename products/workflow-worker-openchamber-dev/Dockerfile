# syntax=docker/dockerfile:1
# Dev image: workflow-worker-wd261202 + OpenChamber + s6-overlay
# Custom nodes are compressed at build time and unpacked at container startup.
ARG BASE_IMAGE=product/workflow-worker-wd261202:v0.1-wd261202
FROM ${BASE_IMAGE}

ARG S6_OVERLAY_VERSION=3.2.0.2
ARG NODE_MAJOR=24
ARG OPENCHAMBER_VERSION=2.11.0
ARG OPENCODE_VERSION=1.19.6

ENV DEBIAN_FRONTEND=noninteractive \
    S6_KEEP_ENV=1 \
    ENABLE_COMFYUI=1 \
    ENABLE_WORKER_API=1 \
    ENABLE_OPENCHAMBER=1 \
    OPENCHAMBER_HOST=0.0.0.0 \
    OPENCHAMBER_PORT=4096 \
    OPENCHAMBER_DATA_DIR=/var/lib/openchamber \
    OPENCHAMBER_WORKSPACE_DIR=/workspace \
    COMFYUI_LISTEN_HOST=127.0.0.1 \
    COMFYUI_PORT=8188 \
    WORKER_API_HOST=127.0.0.1 \
    WORKER_API_PORT=8080 \
    CUSTOM_NODES_ARCHIVE=/opt/comfyui-assets/custom_nodes.tar.zst \
    CUSTOM_NODES_DIR=/opt/ComfyUI/custom_nodes

SHELL ["/bin/bash", "-lc"]

# OS deps + s6-overlay + nodejs
ADD https://github.com/just-containers/s6-overlay/releases/download/v${S6_OVERLAY_VERSION}/s6-overlay-noarch.tar.xz /tmp/s6-overlay-noarch.tar.xz
ADD https://github.com/just-containers/s6-overlay/releases/download/v${S6_OVERLAY_VERSION}/s6-overlay-x86_64.tar.xz /tmp/s6-overlay-x86_64.tar.xz
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl xz-utils zstd git openssh-client jq procps; \
    tar -C / -Jxpf /tmp/s6-overlay-noarch.tar.xz; \
    tar -C / -Jxpf /tmp/s6-overlay-x86_64.tar.xz; \
    rm -f /tmp/s6-overlay-noarch.tar.xz /tmp/s6-overlay-x86_64.tar.xz; \
    curl -fsSL https://deb.nodesource.com/setup_${NODE_MAJOR}.x | bash -; \
    apt-get install -y --no-install-recommends nodejs; \
    npm install -g opencode-ai@${OPENCODE_VERSION} @openchamber/web@${OPENCHAMBER_VERSION} --ignore-scripts; \
    node /usr/lib/node_modules/opencode-ai/postinstall.mjs || true; \
    npm rebuild -g @parcel/watcher node-pty @lydell/node-pty bun-pty || true; \
    apt-get clean; rm -rf /var/lib/apt/lists/*

# Compress custom nodes (build-time delivery) then remove expanded dir.
# NOTE: when building FROM an image that already contains expanded nodes, this
# preserves the startup-unpack mechanism but does not shrink prior layers.
RUN set -eux; \
    mkdir -p /opt/comfyui-assets; \
    test -d /opt/ComfyUI/custom_nodes; \
    tar --zstd -cf "${CUSTOM_NODES_ARCHIVE}" -C /opt/ComfyUI custom_nodes; \
    rm -rf /opt/ComfyUI/custom_nodes; \
    mkdir -p /opt/ComfyUI/custom_nodes

# Skills (baked into image for OpenChamber/OpenCode agents)
COPY products/workflow-worker-openchamber-dev/skills/ /opt/openchamber/skills/

# s6 services + scripts
COPY products/workflow-worker-openchamber-dev/s6/ /etc/s6-overlay/
RUN chmod +x /etc/s6-overlay/scripts/*.sh /etc/s6-overlay/s6-rc.d/*/run /etc/s6-overlay/s6-rc.d/*/finish /etc/s6-overlay/s6-rc.d/*/up 2>/dev/null || true

EXPOSE 4096 8080 8188
VOLUME ["/workspace", "/models", "/output", "/input", "/var/lib/openchamber", "/var/lib/worker"]
ENTRYPOINT ["/init"]
CMD []
