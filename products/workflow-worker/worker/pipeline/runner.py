"""Orchestrate: workflow download → model download → execute → upload → callback.

Order is mandatory. Any stage failure stops execution and triggers a failed callback.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from worker.api.schemas import (
    CallbackPayload,
    JobCreate,
    JobError,
    JobRecord,
    JobStatus,
)
from worker.callback.client import CallbackClient
from worker.comfy.client import ComfyClient
from worker.comfy.process import ComfyProcess
from worker.config import Settings
from worker.models.fetcher import ModelFetcher, parse_model_file_spec
from worker.output.uploader import ResultUploader
from worker.util.errors import StageError
from worker.workflow.fetcher import WorkflowFetcher

logger = logging.getLogger(__name__)

STAGE_WORKFLOW = "workflow_fetch"
STAGE_MODEL = "model_fetch"
STAGE_EXECUTE = "execute"
STAGE_UPLOAD = "upload"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class JobRunner:
    def __init__(
        self,
        settings: Settings,
        *,
        workflow_fetcher: WorkflowFetcher | None = None,
        model_fetcher: ModelFetcher | None = None,
        comfy_client: ComfyClient | None = None,
        comfy_process: ComfyProcess | None = None,
        uploader: ResultUploader | None = None,
        callback_client: CallbackClient | None = None,
        on_update: Callable[[JobRecord], None | Awaitable[None]] | None = None,
        repo: Any = None,
    ) -> None:
        self.settings = settings
        self.workflow_fetcher = workflow_fetcher or WorkflowFetcher(settings)
        self.model_fetcher = model_fetcher or ModelFetcher(settings)
        self.comfy_client = comfy_client or ComfyClient(settings)
        self.comfy_process = comfy_process or ComfyProcess(settings)
        self.uploader = uploader or ResultUploader(settings)
        self.callback_client = callback_client or CallbackClient(settings)
        self.on_update = on_update
        self._repo = repo
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_jobs)

    async def _emit(self, record: JobRecord) -> None:
        if self._repo is not None:
            try:
                await self._repo.upsert(record)
            except Exception:  # noqa: BLE001
                logger.exception("failed to persist job state job_id=%s", record.job_id)
        if self.on_update:
            result = self.on_update(record)
            if inspect.isawaitable(result):
                await result

    async def run(self, job: JobCreate, record: JobRecord) -> JobRecord:
        async with self._semaphore:
            return await self._run_inner(job, record)

    async def _run_inner(self, job: JobCreate, record: JobRecord) -> JobRecord:
        record.started_at = _utcnow()
        stages_done: list[str] = []
        try:
            # 1) Download workflow via external API
            record.status = JobStatus.downloading_workflow
            record.stage = STAGE_WORKFLOW
            await self._emit(record)
            loaded, _cached = await self.workflow_fetcher.ensure_bundle(
                job.workflow_id, job.workflow_version
            )
            stages_done.append(STAGE_WORKFLOW)
            logger.info(
                "stage_ok run_id=%s stage=%s workflow=%s@%s",
                job.run_id,
                STAGE_WORKFLOW,
                job.workflow_id,
                job.workflow_version,
            )

            # 2) Download models via external API (prefer API manifest over bundle)
            record.status = JobStatus.downloading_models
            record.stage = STAGE_MODEL
            await self._emit(record)
            manifest = await self.workflow_fetcher.fetch_models_manifest(
                job.workflow_id, job.workflow_version
            )
            if not manifest and loaded.models:
                manifest = loaded.models
            specs = [parse_model_file_spec(m) for m in manifest]
            if specs:
                await self.model_fetcher.fetch_all(specs)
            stages_done.append(STAGE_MODEL)
            logger.info(
                "stage_ok run_id=%s stage=%s count=%s",
                job.run_id,
                STAGE_MODEL,
                len(specs),
            )

            # 3) Execute on ComfyUI
            record.status = JobStatus.running
            record.stage = STAGE_EXECUTE
            await self._emit(record)
            if not await self.comfy_process.is_ready():
                raise StageError(STAGE_EXECUTE, "ComfyUI is not ready")
            workflow = self._apply_params(
                loaded.workflow, job.params, getattr(loaded, "param_bindings", {})
            )
            prompt_id = await self.comfy_client.queue_prompt(workflow)
            record.comfy_prompt_id = prompt_id
            history = await self.comfy_client.wait_history(
                prompt_id, timeout_seconds=float(job.timeout_seconds)
            )
            output_files = await self.comfy_client.collect_output_files(history)
            stages_done.append(STAGE_EXECUTE)
            logger.info(
                "stage_ok run_id=%s stage=%s prompt_id=%s files=%s",
                job.run_id,
                STAGE_EXECUTE,
                prompt_id,
                len(output_files),
            )

            # 4) Upload
            record.status = JobStatus.uploading
            record.stage = STAGE_UPLOAD
            await self._emit(record)
            output_spec = job.output if isinstance(job.output, dict) else job.output.model_dump()
            upload_meta = await self.uploader.upload(output_files, output_spec)
            stages_done.append(STAGE_UPLOAD)

            record.status = JobStatus.succeeded
            record.stage = None
            record.output = upload_meta
            record.finished_at = _utcnow()
            await self._emit(record)
            await self._callback(job, record)
            return record
        except Exception as exc:  # noqa: BLE001 — convert to failed record
            stage = getattr(exc, "stage", None) or record.stage or "unknown"
            code = getattr(exc, "code", None) or "JOB_FAILED"
            message = getattr(exc, "message", None) or str(exc)
            details = getattr(exc, "details", None)
            record.status = JobStatus.failed
            record.stage = stage
            record.error = JobError(
                code=str(code), message=str(message), stage=stage, details=details
            )
            record.finished_at = _utcnow()
            await self._emit(record)
            logger.exception(
                "job_failed run_id=%s stage=%s err=%s stages_done=%s",
                job.run_id,
                stage,
                message,
                stages_done,
            )
            await self._callback(job, record)
            return record

    def _apply_params(
        self,
        workflow: dict[str, Any],
        params: dict[str, Any],
        bindings: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Apply API params through named node bindings from params.json."""
        if not params:
            return workflow
        import copy

        graph = copy.deepcopy(workflow)
        graph.pop("_worker_param_bindings", None)
        binding = bindings or {}
        if not binding:
            return graph

        def apply_target(target: Any, value: Any) -> None:
            if not isinstance(target, dict):
                return
            node_id = str(target.get("node_id") or "")
            input_name = target.get("input") or target.get("input_name")
            if node_id in graph and input_name and isinstance(graph[node_id], dict):
                inputs = graph[node_id].setdefault("inputs", {})
                inputs[str(input_name)] = value

        for param_key, target in binding.items():
            if param_key not in params:
                continue
            if isinstance(target, dict) and isinstance(target.get("targets"), list):
                for item in target["targets"]:
                    apply_target(item, params[param_key])
            else:
                apply_target(target, params[param_key])
        return graph

    async def _callback(self, job: JobCreate, record: JobRecord) -> None:
        payload = CallbackPayload(
            job_id=job.job_id,
            run_id=job.run_id,
            status=(
                "succeeded"
                if record.status == JobStatus.succeeded
                else "cancelled"
                if record.status == JobStatus.cancelled
                else "failed"
            ),
            stage=record.stage,
            error=record.error,
            output=record.output,
            started_at=record.started_at,
            finished_at=record.finished_at,
            metrics={"comfy_prompt_id": record.comfy_prompt_id} if record.comfy_prompt_id else None,
        )
        await self.callback_client.send(payload, callback_url=job.callback_url)
