# =============================================================================
# Product: workflow-worker (aka product-worker)
# Generic ComfyUI executor: signed jobs -> external API workflow download ->
# model download (HF -> ModelScope -> OSS) -> run -> upload -> callback.
# No price / payment / amount / refund logic in this image.
# Built on: Python 3.12, CUDA 12.9, PyTorch 2.8.0+cu129, ComfyUI v0.49.0-torch2.8
# =============================================================================

ARG BASE_IMAGE=engine/comfyui:v0.49.0-torch2.8
FROM ${BASE_IMAGE}

ENV WORKER_API_PORT=8080 \
    COMFYUI_PORT=8188 \
    COMFYUI_LISTEN_HOST=127.0.0.1 \
    MODEL_CACHE_DIR=/var/lib/worker/models \
    WORKFLOW_BUNDLE_CACHE_DIR=/var/lib/worker/bundles \
    WORKFLOW_BUNDLE_LOCAL_DIR= \
    WEIGHTS_ROOT=/models \
    MODEL_SOURCE_ORDER=hf,modelscope,oss \
    DATABASE_URL=sqlite+aiosqlite:////var/lib/worker/worker.db \
    PYTHONPATH=/opt/worker \
    HF_HOME=/models/hf

COPY requirements.txt /tmp/workflow-worker-requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/workflow-worker-requirements.txt \
    && rm -f /tmp/workflow-worker-requirements.txt

COPY worker/ /opt/worker/worker/
COPY workflow-bundles/ /opt/worker/workflow-bundles/
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh \
    && mkdir -p /models /output /input \
               /var/lib/worker/models \
               /var/lib/worker/bundles \
               /opt/ComfyUI/models/diffusion_models \
               /opt/ComfyUI/models/text_encoders \
               /opt/ComfyUI/models/vae \
               /opt/ComfyUI/output \
               /opt/ComfyUI/input

EXPOSE 8080 8188
WORKDIR /opt/ComfyUI

VOLUME ["/models", "/output", "/input", "/var/lib/worker/models", "/var/lib/worker/bundles"]

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["worker"]
