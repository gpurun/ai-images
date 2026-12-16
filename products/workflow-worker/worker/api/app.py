"""FastAPI internal API for the workflow worker."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from worker import __version__
from worker.api.auth import verify_job_token
from worker.api.schemas import (
    HealthResponse,
    JobCreate,
    JobCreateResponse,
    JobRecord,
    JobStatus,
    WorkflowSyncRequest,
    WorkflowSyncResponse,
)
from worker.comfy.process import ComfyProcess
from worker.config import Settings, get_settings
from worker.pipeline.runner import JobRunner
from worker.util.errors import AuthError
from worker.workflow.fetcher import WorkflowFetcher

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_app(
    settings: Settings | None = None,
    *,
    runner: JobRunner | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="workflow-worker", version=__version__, docs_url=None, redoc_url=None)

    jobs: dict[str, JobRecord] = {}
    tasks: dict[str, asyncio.Task[Any]] = {}
    lock = asyncio.Lock()

    def _store_update(record: JobRecord) -> None:
        jobs[record.job_id] = record

    job_runner = runner or JobRunner(settings, on_update=_store_update)
    comfy = ComfyProcess(settings)

    app.state.settings = settings
    app.state.jobs = jobs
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
        status = "ok" if ready and cache_ok else "degraded"
        return HealthResponse(
            status=status,
            comfyui_ready=ready,
            cache_writable=cache_ok,
            version=__version__,
        )

    @app.post("/internal/jobs", response_model=JobCreateResponse)
    async def create_job(body: JobCreate) -> JobCreateResponse:
        try:
            verify_job_token(
                body.token,
                settings.job_token_hmac_secret,
                expected=body,
            )
        except AuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

        async with lock:
            if body.job_id in jobs:
                existing = jobs[body.job_id]
                return JobCreateResponse(job_id=existing.job_id, status=existing.status)
            record = JobRecord(
                job_id=body.job_id,
                run_id=body.run_id,
                workflow_id=body.workflow_id,
                workflow_version=body.workflow_version,
                status=JobStatus.queued,
                created_at=_utcnow(),
            )
            jobs[body.job_id] = record

        task = asyncio.create_task(job_runner.run(body, record), name=f"job-{body.job_id}")
        tasks[body.job_id] = task

        def _done(t: asyncio.Task[Any]) -> None:
            try:
                t.result()
            except Exception:  # noqa: BLE001
                logger.exception("background job crashed job_id=%s", body.job_id)

        task.add_done_callback(_done)
        return JobCreateResponse(job_id=body.job_id, status=JobStatus.queued)

    @app.get("/internal/jobs/{job_id}", response_model=JobRecord)
    async def get_job(job_id: str) -> JobRecord:
        record = jobs.get(job_id)
        if record is None:
            raise HTTPException(status_code=404, detail="job not found")
        return record

    @app.post("/internal/jobs/{job_id}/cancel", response_model=JobRecord)
    async def cancel_job(job_id: str) -> JobRecord:
        record = jobs.get(job_id)
        if record is None:
            raise HTTPException(status_code=404, detail="job not found")
        task = tasks.get(job_id)
        if task and not task.done():
            task.cancel()
        if record.status not in (JobStatus.succeeded, JobStatus.failed, JobStatus.cancelled):
            record.status = JobStatus.cancelled
            record.finished_at = _utcnow()
            record.stage = "cancelled"
        return record

    @app.post("/internal/workflows/sync", response_model=WorkflowSyncResponse)
    async def sync_workflow(body: WorkflowSyncRequest) -> WorkflowSyncResponse:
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

    @app.exception_handler(AuthError)
    async def auth_handler(_request: Request, exc: AuthError) -> JSONResponse:
        return JSONResponse(status_code=401, content={"detail": str(exc)})

    return app
