# =============================================================================
# Product: workflow-worker-wd261202
# WD261202 dynamic workflow worker: workflow-worker runtime + WD custom nodes.
# Built for A-class smoke first (QwenImage / validation), supports B-class once
# model sources + compatibility are verified.
# =============================================================================

ARG BASE_IMAGE=engine/comfyui:v0.49.0-torch2.8
FROM ${BASE_IMAGE}

ENV WORKER_API_PORT=8080 \
    COMFYUI_PORT=8188 \
    COMFYUI_LISTEN_HOST=127.0.0.1 \
    MODEL_CACHE_DIR=/var/lib/worker/models \
    WORKFLOW_BUNDLE_CACHE_DIR=/var/lib/worker/bundles \
    WORKFLOW_BUNDLE_LOCAL_DIR=/opt/worker/workflow-bundles \
    WEIGHTS_ROOT=/models \
    MODEL_SOURCE_ORDER=hf,modelscope,oss \
    DATABASE_URL=sqlite+aiosqlite:////var/lib/worker/worker.db \
    PYTHONPATH=/opt/worker \
    HF_HOME=/models/hf

# Worker runtime deps (no torch/cuda pins; comes from engine/comfyui)
COPY products/workflow-worker/requirements.txt /tmp/workflow-worker-requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/workflow-worker-requirements.txt \
    && rm -f /tmp/workflow-worker-requirements.txt

# WD custom nodes (pinned to ENV_MANIFEST commits where available)
ARG COMFYUI_KJNODES_REF=3775437
ARG COMFYUI_QWEN_TTS_REF=f8f029f
ARG COMFYUI_QWEN3_TTS_REF=17c22ad
ARG COMFYUI_VHS_REF=775ae69
ARG COMFYUI_MINIMAX_H3_T8_REF=dc35b4e
ARG RGTHREE_REF=bc48c6a

COPY products/workflow-worker-wd261202/custom_nodes_packages/patches/ /tmp/custom-node-patches/
RUN set -eux; \
    cd /opt/ComfyUI/custom_nodes; \
    clone_pin() { local url="$1" name="$2" ref="$3"; git clone --filter=blob:none --no-checkout "$url" "$name"; git -C "$name" checkout "$ref"; }; \
    clone_pin https://github.com/kijai/ComfyUI-KJNodes.git ComfyUI-KJNodes ${COMFYUI_KJNODES_REF}; \
    clone_pin https://github.com/flybirdxx/ComfyUI-Qwen-TTS.git ComfyUI-Qwen-TTS ${COMFYUI_QWEN_TTS_REF}; \
    git -C ComfyUI-Qwen-TTS apply /tmp/custom-node-patches/ComfyUI-Qwen-TTS.local-fixes.patch; \
    clone_pin https://github.com/rekuenkdr/ComfyUI-Qwen3-TTS.git ComfyUI-Qwen3-TTS ${COMFYUI_QWEN3_TTS_REF}; \
    clone_pin https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git ComfyUI-VideoHelperSuite ${COMFYUI_VHS_REF}; \
    clone_pin https://github.com/T8mars/comfyui-minimax-h3-audio-T8.git comfyui-minimax-h3-audio-T8 ${COMFYUI_MINIMAX_H3_T8_REF}; \
    clone_pin https://github.com/rgthree/rgthree-comfy.git rgthree-comfy ${RGTHREE_REF}

# Install custom node deps without replacing torch/torchaudio.
RUN set -eux; \
    apt-get update && apt-get install -y --no-install-recommends sox ffmpeg libsndfile1 && rm -rf /var/lib/apt/lists/*; \
    python -m pip install --no-cache-dir \
      opencv-python-headless imageio-ffmpeg \
      onnxruntime insightface \
      qwen-tts modelscope soundfile librosa; \
    for req in \
      /opt/ComfyUI/custom_nodes/ComfyUI-KJNodes/requirements.txt \
      /opt/ComfyUI/custom_nodes/ComfyUI-VideoHelperSuite/requirements.txt \
      /opt/ComfyUI/custom_nodes/ComfyUI-Qwen-TTS/requirements.txt \
      /opt/ComfyUI/custom_nodes/ComfyUI-Qwen3-TTS/requirements.txt \
      /opt/ComfyUI/custom_nodes/comfyui-minimax-h3-audio-T8/requirements.txt \
      /opt/ComfyUI/custom_nodes/rgthree-comfy/requirements.txt; do \
        if [ -f "$req" ]; then \
          grep -vE '^(torch|torchvision|torchaudio|opencv-python)([=<>!]|$)' "$req" > /tmp/node-req.txt || true; \
          if [ -s /tmp/node-req.txt ]; then python -m pip install --no-cache-dir -r /tmp/node-req.txt; fi; \
        fi; \
    done; \
    rm -f /tmp/node-req.txt

# Local/custom WD nodes (not reliably pinned by public repo in ENV_MANIFEST)
COPY products/workflow-worker-wd261202/custom_nodes/ComfyUI-MRV7QA /opt/ComfyUI/custom_nodes/ComfyUI-MRV7QA
COPY products/workflow-worker-wd261202/custom_nodes/ComfyUI-ComfyMathExpression /opt/ComfyUI/custom_nodes/ComfyUI-ComfyMathExpression
COPY products/workflow-worker-wd261202/custom_nodes/websocket_image_save.py /opt/ComfyUI/custom_nodes/websocket_image_save.py

# Worker code + converted WD bundles
COPY products/workflow-worker/worker/ /opt/worker/worker/
COPY products/workflow-worker/workflow-bundles/ /opt/worker/workflow-bundles/
COPY products/workflow-worker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh \
    && mkdir -p /models /output /input \
               /var/lib/worker/models \
               /var/lib/worker/bundles \
               /opt/ComfyUI/models/diffusion_models \
               /opt/ComfyUI/models/text_encoders \
               /opt/ComfyUI/models/vae \
               /opt/ComfyUI/models/loras \
               /opt/ComfyUI/models/upscale_models \
               /opt/ComfyUI/output \
               /opt/ComfyUI/input

# Safety: keep engine torch stack intact
RUN python -m pip install --force-reinstall --no-deps \
      torch==2.8.0+cu129 torchvision==0.23.0+cu129 torchaudio==2.8.0+cu129 \
      --index-url https://download.pytorch.org/whl/cu129

EXPOSE 8080 8188
WORKDIR /opt/ComfyUI
VOLUME ["/models", "/output", "/input", "/var/lib/worker/models", "/var/lib/worker/bundles"]
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["worker"]
