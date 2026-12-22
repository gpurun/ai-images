"""FastAPI app for the workflow worker.

Production runtime is the active claim loop (WorkerPoller); the HTTP surface is
limited to /healthz plus local/dev workflow helpers. gpurun never calls worker.
"""

from __future__ import annotations

import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from worker import __version__
from worker.api.schemas import (
    CallbackPayload,
    HealthResponse,
    JobError,
    JobRecord,
    WorkflowPackageRequest,
    WorkflowPackageResponse,
    WorkflowSyncRequest,
    WorkflowSyncResponse,
)
from worker.comfy.process import ComfyProcess
from worker.config import Settings, get_settings
from worker.db.engine import get_session_factory, init_db
from worker.db.repo import JobRepository
from worker.gpurun.client import GpurunClient
from worker.pipeline.runner import JobRunner
from worker.runtime.poller import WorkerPoller
from worker.util.errors import AuthError
from worker.workflow.bundler import BundleBuildError, build_bundle
from worker.workflow.fetcher import WorkflowFetcher

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_app(
    settings: Settings | None = None,
    *,
    runner: JobRunner | None = None,
    poller: WorkerPoller | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    jobs: dict[str, JobRecord] = {}
    repo_ref: dict[str, JobRepository | None] = {"repo": None}
    comfy = ComfyProcess(settings)

    async def _store_update(record: JobRecord) -> None:
        jobs[record.job_id] = record
        repo = repo_ref["repo"]
        if repo is not None:
            try:
                await repo.upsert(record)
            except Exception:  # noqa: BLE001
                logger.exception("failed to persist job state job_id=%s", record.job_id)

    job_runner = runner or JobRunner(settings, on_update=_store_update)
    job_runner.on_update = _store_update
    worker_poller = poller or WorkerPoller(
        settings,
        job_runner,
        client=GpurunClient(settings),
    )
    worker_poller.jobs = jobs

    async def _recover_inflight(repo: JobRepository) -> None:
        rows = await repo.list_inflight()
        if not rows:
            return
        logger.warning("recovering inflight jobs after restart count=%s", len(rows))
        for row in rows:
            await repo.mark_failed(
                row.job_id,
                code="WORKER_RESTARTED",
                message="worker restarted before completion",
                stage=row.stage or "startup_recovery",
            )
            payload = row.payload_json or {}
            callback_url = payload.get("callback_url") if isinstance(payload, dict) else None
            if not callback_url:
                continue
            try:
                await job_runner.callback_client.send(
                    CallbackPayload(
                        job_id=row.job_id,
                        run_id=row.run_id,
                        worker_job_id=row.job_id,
                        status="failed",
                        stage=row.stage or "startup_recovery",
                        error=JobError(
                            code="WORKER_RESTARTED",
                            message="worker restarted before completion",
                            stage=row.stage or "startup_recovery",
                        ),
                        output=row.output,
                        started_at=row.started_at,
                        finished_at=_utcnow(),
                        metrics={"recovered": True},
                    ),
                    callback_url=str(callback_url),
                )
            except Exception:  # noqa: BLE001
                logger.exception("failed to send recovery callback job_id=%s", row.job_id)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.ensure_local_dirs()
        await init_db(settings.database_url)
        repo = JobRepository(get_session_factory(settings.database_url))
        repo_ref["repo"] = repo
        job_runner._repo = repo  # type: ignore[attr-defined]
        app.state.repo = repo
        await _recover_inflight(repo)
        worker_poller.start()
        try:
            yield
        finally:
            await worker_poller.stop()

    app = FastAPI(
        title="workflow-worker",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.poller = worker_poller
    app.state.runner = job_runner
    app.state.comfy = comfy

    @app.get("/healthz", response_model=HealthResponse)
    async def healthz() -> HealthResponse:
        cache_ok = True
        try:
            for path in (settings.model_cache_dir, settings.workflow_bundle_cache_dir):
                os.makedirs(path, exist_ok=True)
                probe = os.path.join(path, ".write_probe")
                with open(probe, "w", encoding="utf-8") as fh:
                    fh.write("ok")
                os.unlink(probe)
        except OSError:
            cache_ok = False
        ready = await comfy.is_ready()
        poller_ok = worker_poller.running
        bound_workflow = bool((os.environ.get("WORKFLOW_ID") or os.environ.get("WORKFLOW_IDS") or "").strip())
        claim_config_ok = bool(settings.gpurun_base_url and settings.worker_credential and settings.worker_id)
        if bound_workflow and not claim_config_ok:
            logger.warning(
                "workflow-bound worker missing claim config: GPURUN_BASE_URL/WORKFLOW_WORKER_TOKEN/WORKER_ID required"
            )
        status = "ok" if ready and cache_ok and poller_ok and (not bound_workflow or claim_config_ok) else "degraded"
        return HealthResponse(status=status, comfyui_ready=ready, cache_writable=cache_ok, version=__version__)

    @app.get("/internal/workflows")
    async def list_workflows(request: Request) -> dict[str, Any]:
        _require_worker_auth(request)
        root = (settings.workflow_bundle_local_dir or "").strip()
        if not root:
            return {"bundles": [], "source": "remote"}
        base = Path(root)
        index = base / "index.json"
        if index.is_file():
            return {"source": "local", **json.loads(index.read_text(encoding="utf-8"))}
        bundles: list[dict[str, Any]] = []
        for wf_json in sorted(base.glob("*/*/workflow.json")):
            version = wf_json.parent.name
            slug = wf_json.parents[1].name
            wf_id = slug
            meta = wf_json.parent / "bundle.json"
            if meta.is_file():
                try:
                    m = json.loads(meta.read_text(encoding="utf-8"))
                    wf_id = str(m.get("workflow_id") or wf_id)
                except Exception:  # noqa: BLE001
                    pass
            bundles.append({"workflow_id": wf_id, "version": version, "slug": slug, "path": f"{slug}/{version}"})
        bundles.sort(key=lambda x: (str(x.get("workflow_id")), str(x.get("version"))))
        return {"source": "local", "bundles": bundles}

    @app.post("/internal/workflows/sync", response_model=WorkflowSyncResponse)
    async def sync_workflow(body: WorkflowSyncRequest, request: Request) -> WorkflowSyncResponse:
        _require_worker_auth(request)
        fetcher = WorkflowFetcher(settings)
        try:
            loaded, cached = await fetcher.ensure_bundle(
                body.workflow_id, body.version, expected_sha256=body.sha256
            )
            return WorkflowSyncResponse(
                workflow_id=body.workflow_id,
                version=body.version,
                local_path=str(loaded.root),
                cached=cached,
                sha256=body.sha256,
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        finally:
            await fetcher.aclose()

    def _require_worker_auth(request: Request) -> None:
        expected = settings.worker_credential
        if expected and (request.headers.get("authorization") or "") != f"Bearer {expected}":
            raise HTTPException(status_code=401, detail="unauthorized")

    @app.post("/internal/workflows/package", response_model=WorkflowPackageResponse)
    async def package_workflow(body: WorkflowPackageRequest, request: Request) -> WorkflowPackageResponse:
        _require_worker_auth(request)
        root = (settings.workflow_bundle_local_dir or "").strip()
        if not root:
            raise HTTPException(status_code=400, detail="WORKFLOW_BUNDLE_LOCAL_DIR is not configured")
        try:
            result = build_bundle(
                output_root=root,
                workflow=body.workflow,
                workflow_id=body.workflow_id,
                version=body.version,
                slug=body.slug,
                title=body.title,
                description=body.description,
                category=body.category,
                gpu=body.gpu,
                timeout_seconds=body.timeout_seconds,
                expose_params=body.expose_params,
                custom_nodes=body.custom_nodes,
                model_overrides=body.model_overrides,
                update_index=body.update_index,
                build_archive=True,
            )
        except BundleBuildError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        files = sorted([p.name for p in result.bundle_dir.iterdir() if p.is_file()])
        if result.archive_path and result.archive_path.exists():
            files = sorted(set(files + [result.archive_path.name]))
        return WorkflowPackageResponse(
            workflow_id=result.workflow_id,
            version=result.version,
            slug=result.slug,
            bundle_dir=str(result.bundle_dir),
            index_path=str(result.index_path),
            files=files,
            archive_path=str(result.archive_path) if result.archive_path else None,
            archive_sha256=result.archive_sha256,
            archive_size_bytes=result.archive_size_bytes,
        )

    @app.exception_handler(AuthError)
    async def auth_handler(_request: Request, exc: AuthError) -> JSONResponse:
        return JSONResponse(status_code=401, content={"detail": str(exc)})

    return app
