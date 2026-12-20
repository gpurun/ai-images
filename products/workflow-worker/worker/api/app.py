"""FastAPI internal API for the workflow worker."""

from __future__ import annotations

import asyncio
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
from worker.api.auth import verify_job_token
from worker.api.schemas import (
    HealthResponse,
    JobCreate,
    JobCreateResponse,
    JobError,
    JobRecord,
    JobStatus,
    WorkflowPackageRequest,
    WorkflowPackageResponse,
    WorkflowSyncRequest,
    WorkflowSyncResponse,
)
from worker.comfy.process import ComfyProcess
from worker.config import Settings, get_settings
from worker.db.engine import get_session_factory, init_db
from worker.db.repo import JobRepository
from worker.pipeline.runner import JobRunner
from worker.util.errors import AuthError
from worker.workflow.fetcher import WorkflowFetcher
from worker.workflow.bundler import build_bundle, BundleBuildError

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _row_to_record(row: Any) -> JobRecord:
    return JobRecord(
        job_id=row.job_id,
        run_id=row.run_id,
        workflow_id=row.workflow_id,
        workflow_version=row.workflow_version,
        status=JobStatus(row.status),
        stage=row.stage,
        error=JobError.model_validate(row.error) if row.error else None,
        output=row.output,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        comfy_prompt_id=row.comfy_prompt_id,
    )


def create_app(
    settings: Settings | None = None,
    *,
    runner: JobRunner | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    jobs: dict[str, JobRecord] = {}
    tasks: dict[str, asyncio.Task[Any]] = {}
    lock = asyncio.Lock()
    comfy = ComfyProcess(settings)
    repo_ref: dict[str, JobRepository | None] = {"repo": None}

    async def _store_update(record: JobRecord) -> None:
        jobs[record.job_id] = record
        repo = repo_ref["repo"]
        if repo is not None:
            await repo.upsert(record)

    job_runner = runner or JobRunner(settings, on_update=_store_update)

    async def _recover_inflight(repo: JobRepository) -> None:
        rows = await repo.list_inflight()
        if not rows:
            return
        logger.warning("recovering inflight jobs after restart count=%s", len(rows))
        for row in rows:
            await repo.mark_failed(row.job_id, code="WORKER_RESTARTED", message="worker restarted before completion", stage=row.stage or "startup_recovery")
            payload = row.payload_json or {}
            callback_url = payload.get("callback_url") if isinstance(payload, dict) else None
            if callback_url:
                try:
                    await job_runner.callback_client.send(
                        CallbackPayload(
                            job_id=row.job_id,
                            run_id=row.run_id,
                            worker_job_id=row.job_id,
                            status="failed",
                            stage=row.stage or "startup_recovery",
                            error=JobError(code="WORKER_RESTARTED", message="worker restarted before completion", stage=row.stage or "startup_recovery"),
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
        app.state.repo = repo
        app.state.runner._repo = repo  # type: ignore[attr-defined]
        await _recover_inflight(repo)
        yield

    app = FastAPI(title="workflow-worker", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.settings = settings
    app.state.jobs = jobs
    app.state.runner = job_runner
    app.state.comfy = comfy
    app.state.tasks = tasks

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
        return HealthResponse(status=status, comfyui_ready=ready, cache_writable=cache_ok, version=__version__)

    @app.get("/internal/workflows")
    async def list_workflows(request: Request) -> dict[str, Any]:
        _require_worker_auth(request)
        """List local workflow bundles when WORKFLOW_BUNDLE_LOCAL_DIR is configured."""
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
                except Exception:
                    pass
            bundles.append({"workflow_id": wf_id, "version": version, "slug": slug, "path": f"{slug}/{version}"})
        bundles.sort(key=lambda x: (str(x.get("workflow_id")), str(x.get("version"))))
        return {"source": "local", "bundles": bundles}

    @app.post("/internal/jobs", response_model=JobCreateResponse)
    async def create_job(body: JobCreate) -> JobCreateResponse:
        try:
            verify_job_token(body.token, settings.job_token_hmac_secret, expected=body)
        except AuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

        async with lock:
            if body.job_id in jobs:
                existing = jobs[body.job_id]
                return JobCreateResponse(job_id=existing.job_id, status=existing.status)
            repo = repo_ref["repo"]
            if repo is not None:
                row = await repo.get(body.job_id)
                if row is not None:
                    existing = _row_to_record(row)
                    jobs[body.job_id] = existing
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
            if repo is not None:
                await repo.upsert(record, payload=body.model_dump(mode="json"))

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
        if record is not None:
            return record
        repo = repo_ref["repo"]
        if repo is not None:
            row = await repo.get(job_id)
            if row is not None:
                return _row_to_record(row)
        raise HTTPException(status_code=404, detail="job not found")

    @app.post("/internal/jobs/{job_id}/cancel", response_model=JobRecord)
    async def cancel_job(job_id: str, request: Request) -> JobRecord:
        _require_worker_auth(request)
        record = jobs.get(job_id)
        if record is None:
            repo = repo_ref["repo"]
            if repo is not None:
                row = await repo.get(job_id)
                if row is not None:
                    record = _row_to_record(row)
                    jobs[job_id] = record
        if record is None:
            raise HTTPException(status_code=404, detail="job not found")
        task = tasks.get(job_id)
        if task and not task.done():
            task.cancel()
        if record.status not in (JobStatus.succeeded, JobStatus.failed, JobStatus.cancelled):
            record.status = JobStatus.cancelled
            record.finished_at = _utcnow()
            record.stage = "cancelled"
            repo = repo_ref["repo"]
            if repo is not None:
                await repo.upsert(record)
        return record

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
