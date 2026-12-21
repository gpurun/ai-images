# workflow-worker (product-worker)

Generic ComfyUI execution product image. Same image as ComfyUI (`FROM engine/comfyui:v0.49.0-torch2.8`).

## Responsibilities

1. Verify HMAC-signed job token (no amount/price fields).
2. Download workflow bundle via apps/gpus external API (or local bundle dir in dev).
3. Download models via apps/gpus external API with **HF → ModelScope → OSS** fallback.
4. Load and run on local ComfyUI.
5. Upload results and callback apps/gpus.
6. Persist job state to local SQLite.

**Out of scope:** price, payment, refund, user balances, private user-uploaded workflows.

## Ports

| Port | Service |
|------|---------|
| 8080 | Worker internal API (FastAPI + Uvicorn) |
| 8188 | ComfyUI (localhost by default) |

## Project layout

```text
worker/
  api/        FastAPI routes + auth + schemas
  callback/   apps/gpus callback client
  comfy/      ComfyUI process/client adapter
  db/         SQLAlchemy + SQLite persistence
  models/     model cache + source fallback fetcher
  output/     result uploader
  pipeline/   job orchestration
  util/       errors/hash helpers
  workflow/   bundle fetch/load
workflow-bundles/  WD261202 converted bundles (local dev input)
```

## Local dev (uv)

```bash
cd products/workflow-worker
UV_CACHE_DIR=/tmp/uv-cache uv sync --group dev
UV_CACHE_DIR=/tmp/uv-cache uv run pytest -q

# local bundle smoke (no external API; only /healthz + workflow dev helpers are served)
WORKFLOW_BUNDLE_LOCAL_DIR=./workflow-bundles \
DATABASE_URL=sqlite+aiosqlite:///./.local/worker.db \
WORKFLOW_JOB_HMAC_SECRET=dev-secret \
UV_CACHE_DIR=/tmp/uv-cache uv run uvicorn worker.api.app:create_app --factory --host 0.0.0.0 --port 8080
```

## Runtime model (worker-active)

The worker is the only initiator: it polls `POST /api/internal/workflow-workers/claim`,
executes the claimed job through `JobRunner`, supervises it with
`POST /api/internal/workflow-runs/{runId}/heartbeat`, and reports status via the
signed callback URL. gpus never connects to the worker; there is no
`POST /internal/jobs` runtime endpoint.

## Environment

Key runtime vars:
- `GPURUN_BASE_URL` (gpus base URL; `GPUS_EXTERNAL_API_BASE` still accepted)
- `WORKER_ID` (must match the id registered in gpus)
- `WORKFLOW_WORKER_TOKEN` (per-worker token from gpus console; fallback `WORKFLOW_WORKER_CREDENTIAL`)
- `WORKFLOW_JOB_HMAC_SECRET` (callback/job-token HMAC)
- `POLL_INTERVAL` (seconds, default 2) / `LEASE_SECONDS` (default 60)

Other vars:
- `MODEL_SOURCE_ORDER=hf,modelscope,oss`
- `WORKFLOW_BUNDLE_LOCAL_DIR` (local converted bundles for dev/offline)
- `DATABASE_URL=sqlite+aiosqlite:////var/lib/worker/worker.db`
- `WORKFLOW_ID` / `WORKFLOW_VERSION` (serve bootstrap)

## WD261202 bundles

`workflow-bundles/` contains converted bundles from `WD261202/wd_backup_pack/workflows/*.json`.
Each bundle has `workflow.json`, `models.json`, `resources.json`, `schema.json`, `params.json`, `bundle.json`.
Bundle directories use ASCII slugs (see `BUNDLE_SLUGS` in `tools/build_wd261202_bundles.py`); `workflow_id` remains the original logical identifier and is mapped through `index.json`.
`params.json` defines user-facing `params` names that `JobRunner` applies to concrete ComfyUI nodes; `schema.json` exposes the same fields with defaults/descriptions.
`models.json` is a starter manifest: ModelScope/HF sources are prefilled for known models; `sha256` must be filled after artifact verification.

## Rebuild WD261202 bundles

```bash
python tools/build_wd261202_bundles.py \
  --src ../../WD261202/wd_backup_pack/workflows \
  --out ./workflow-bundles
```

## Implementation status (WD261202)

- Step 1 done: merged `origin/feat/product-worker` worker base.
- Step 2 done: FastAPI/Uvicorn entry kept, uv/pyproject added, SQLite job persistence added.
- Step 3 done: WD261202 workflows converted to standard bundles under `workflow-bundles/` (A/B classified in `index.json`).
- Step 4 next: produce WD custom-node worker image (H3-T8/MRV7QA/Qwen3TTS/VHS/KJ/rgthree) and validate A-class bundles on real ComfyUI.
- Step 5 next: fill `sha256` + verified public sources for B-class models, then smoke test per category.
