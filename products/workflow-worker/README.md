# workflow-worker (product-worker)

Generic ComfyUI execution product image. Same image as ComfyUI (`FROM engine/comfyui:v0.49.0-torch2.8`).

## Responsibilities

1. Verify HMAC-signed job token (no amount/price fields).
2. Download workflow bundle via apps/gpus external API.
3. Download models via apps/gpus external API with **HF → ModelScope → OSS** fallback.
4. Load and run on local ComfyUI.
5. Upload results and callback apps/gpus.

**Out of scope:** price, payment, refund, user balances, private user-uploaded workflows.

## Ports

| Port | Service |
|------|---------|
| 8080 | Worker internal API |
| 8188 | ComfyUI (localhost by default) |

## Build

```bash
./scripts/build.sh products/workflow-worker
# alias
./scripts/build.sh product-worker
```

## Entrypoint modes

- `worker` (default): start ComfyUI in background, then Worker API
- `serve` / `ui`: ComfyUI only; if `WORKFLOW_ID` (+ optional `WORKFLOW_VERSION`) is set, bootstrap downloads the bound workflow/models via external API before starting ComfyUI
- `bash`: shell

## Environment

Key vars: `GPUS_EXTERNAL_API_BASE`, `WORKER_CREDENTIAL`, `JOB_TOKEN_HMAC_SECRET`, `MODEL_SOURCE_ORDER`, `WORKFLOW_ID`, `WORKFLOW_VERSION`.

## Tests (no GPU)

```bash
pip install -r products/workflow-worker/requirements-dev.txt
cd products/workflow-worker && PYTHONPATH=. pytest -q
```
