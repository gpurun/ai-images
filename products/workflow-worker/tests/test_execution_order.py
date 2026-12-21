"""Execution order and failure-stage behavior."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from worker.api.auth import sign_job_token
from worker.api.schemas import JobCreate, JobRecord, JobStatus
from worker.pipeline.runner import (
    STAGE_EXECUTE,
    STAGE_MODEL,
    STAGE_UPLOAD,
    STAGE_WORKFLOW,
    JobRunner,
)
from worker.util.errors import ExecuteError, ModelFetchError, UploadError, WorkflowFetchError
from worker.workflow.loader import LoadedBundle


def _job(settings, **overrides):
    claims = {
        "job_id": "job_1",
        "run_id": "run_1",
        "workflow_id": "wf_demo",
        "workflow_version": "1.0.0",
    }
    token = sign_job_token(claims, settings.job_token_hmac_secret)
    body = {
        "job_id": "job_1",
        "run_id": "run_1",
        "workflow_id": "wf_demo",
        "workflow_version": "1.0.0",
        "workflow_ref": "wf_demo@1.0.0",
        "params": {},
        "output": {"scheme": "none"},
        "timeout_seconds": 30,
        "callback_url": "https://gpus.example.internal/cb",
        "token": token,
    }
    body.update(overrides)
    return JobCreate.model_validate(body)


def _record(job: JobCreate) -> JobRecord:
    return JobRecord(
        job_id=job.job_id,
        run_id=job.run_id,
        workflow_id=job.workflow_id,
        workflow_version=job.workflow_version,
        status=JobStatus.queued,
        created_at=datetime.now(timezone.utc),
    )


@dataclass
class FakeLoaded:
    root: Path
    workflow: dict[str, Any] = field(default_factory=lambda: {"1": {"class_type": "NoOp", "inputs": {}}})
    models: list = field(default_factory=list)
    resources: dict = field(default_factory=dict)
    workflow_path: Path | None = None


class TrackingWorkflowFetcher:
    def __init__(self, fail_at: str | None = None):
        self.calls: list[str] = []
        self.fail_at = fail_at

    async def ensure_bundle(self, workflow_id, version, expected_sha256=None):
        self.calls.append("ensure_bundle")
        if self.fail_at == STAGE_WORKFLOW:
            raise WorkflowFetchError("bundle down")
        return FakeLoaded(root=Path("/tmp/bundle")), False

    async def fetch_models_manifest(self, workflow_id, version):
        self.calls.append("fetch_models_manifest")
        if self.fail_at == "manifest":
            raise WorkflowFetchError("manifest down")
        return [
            {
                "name": "ckpt",
                "target": "checkpoints/a.safetensors",
                "sources": {"oss": {"url": "https://oss.example/a"}},
            }
        ]

    async def aclose(self):
        return None


class TrackingModelFetcher:
    def __init__(self, fail: bool = False):
        self.calls: list[str] = []
        self.fail = fail

    async def fetch_all(self, specs):
        self.calls.append(f"fetch_all:{len(specs)}")
        if self.fail:
            raise ModelFetchError("model failed", name="ckpt", errors=[("hf", "404")])
        return [Path("/tmp/a.safetensors")]

    async def aclose(self):
        return None


class TrackingComfy:
    def __init__(self, fail: bool = False, ready: bool = True):
        self.calls: list[str] = []
        self.fail = fail
        self.ready = ready

    async def is_ready(self):
        self.calls.append("is_ready")
        return self.ready

    async def queue_prompt(self, workflow, client_id=None):
        self.calls.append("queue_prompt")
        if self.fail:
            raise ExecuteError("oom")
        return "prompt-1"

    async def wait_history(self, prompt_id, timeout_seconds, poll_interval=1.0):
        self.calls.append("wait_history")
        return {"outputs": {"1": {"images": [{"filename": "out.png", "subfolder": ""}]}}}

    async def collect_output_files(self, history):
        self.calls.append("collect_output_files")
        return [Path("/tmp/out.png")]

    async def aclose(self):
        return None


class TrackingUploader:
    def __init__(self, fail: bool = False):
        self.calls: list[str] = []
        self.fail = fail

    async def upload(self, files, output_spec):
        self.calls.append("upload")
        if self.fail:
            raise UploadError("upload failed")
        return {"scheme": "none", "files": [str(p) for p in files]}

    async def aclose(self):
        return None


class TrackingCallback:
    def __init__(self):
        self.payloads: list[Any] = []

    async def send(self, payload, callback_url=None):
        self.payloads.append(payload)
        return True

    async def aclose(self):
        return None


@pytest.mark.asyncio
async def test_success_order_workflow_then_models_then_execute(settings, tmp_path):
    wf = TrackingWorkflowFetcher()
    mf = TrackingModelFetcher()
    comfy = TrackingComfy()
    up = TrackingUploader()
    cb = TrackingCallback()
    runner = JobRunner(
        settings,
        workflow_fetcher=wf,  # type: ignore[arg-type]
        model_fetcher=mf,  # type: ignore[arg-type]
        comfy_client=comfy,  # type: ignore[arg-type]
        comfy_process=comfy,  # type: ignore[arg-type]
        uploader=up,  # type: ignore[arg-type]
        callback_client=cb,  # type: ignore[arg-type]
    )
    job = _job(settings)
    record = await runner.run(job, _record(job))
    assert record.status == JobStatus.succeeded
    # Order: ensure_bundle before models, models before queue_prompt
    assert wf.calls == ["ensure_bundle", "fetch_models_manifest"]
    assert mf.calls == ["fetch_all:1"]
    assert comfy.calls[0] == "is_ready"
    assert "queue_prompt" in comfy.calls
    assert up.calls == ["upload"]
    # running callback is emitted when execution starts, terminal callback last
    assert [p.status for p in cb.payloads] == ["running", "succeeded"]
    assert cb.payloads[-1].run_id == "run_1"


@pytest.mark.asyncio
async def test_failure_stage_workflow_fetch(settings):
    wf = TrackingWorkflowFetcher(fail_at=STAGE_WORKFLOW)
    mf = TrackingModelFetcher()
    comfy = TrackingComfy()
    cb = TrackingCallback()
    runner = JobRunner(
        settings,
        workflow_fetcher=wf,  # type: ignore[arg-type]
        model_fetcher=mf,  # type: ignore[arg-type]
        comfy_client=comfy,  # type: ignore[arg-type]
        comfy_process=comfy,  # type: ignore[arg-type]
        uploader=TrackingUploader(),  # type: ignore[arg-type]
        callback_client=cb,  # type: ignore[arg-type]
    )
    job = _job(settings)
    record = await runner.run(job, _record(job))
    assert record.status == JobStatus.failed
    assert record.stage == STAGE_WORKFLOW
    assert record.error and record.error.stage == STAGE_WORKFLOW
    assert mf.calls == []
    assert "queue_prompt" not in comfy.calls
    assert cb.payloads[0].status == "failed"
    assert cb.payloads[0].stage == STAGE_WORKFLOW


@pytest.mark.asyncio
async def test_failure_stage_model_fetch(settings):
    runner = JobRunner(
        settings,
        workflow_fetcher=TrackingWorkflowFetcher(),  # type: ignore[arg-type]
        model_fetcher=TrackingModelFetcher(fail=True),  # type: ignore[arg-type]
        comfy_client=TrackingComfy(),  # type: ignore[arg-type]
        comfy_process=TrackingComfy(),  # type: ignore[arg-type]
        uploader=TrackingUploader(),  # type: ignore[arg-type]
        callback_client=TrackingCallback(),  # type: ignore[arg-type]
    )
    # capture callback via runner attribute
    cb = TrackingCallback()
    runner.callback_client = cb  # type: ignore[assignment]
    job = _job(settings)
    record = await runner.run(job, _record(job))
    assert record.status == JobStatus.failed
    assert record.stage == STAGE_MODEL
    assert cb.payloads[0].stage == STAGE_MODEL


@pytest.mark.asyncio
async def test_failure_stage_execute(settings):
    cb = TrackingCallback()
    runner = JobRunner(
        settings,
        workflow_fetcher=TrackingWorkflowFetcher(),  # type: ignore[arg-type]
        model_fetcher=TrackingModelFetcher(),  # type: ignore[arg-type]
        comfy_client=TrackingComfy(fail=True),  # type: ignore[arg-type]
        comfy_process=TrackingComfy(),  # type: ignore[arg-type]
        uploader=TrackingUploader(),  # type: ignore[arg-type]
        callback_client=cb,  # type: ignore[arg-type]
    )
    job = _job(settings)
    record = await runner.run(job, _record(job))
    assert record.status == JobStatus.failed
    assert record.stage == STAGE_EXECUTE
    assert cb.payloads[0].stage == STAGE_EXECUTE


@pytest.mark.asyncio
async def test_failure_stage_upload(settings):
    cb = TrackingCallback()
    runner = JobRunner(
        settings,
        workflow_fetcher=TrackingWorkflowFetcher(),  # type: ignore[arg-type]
        model_fetcher=TrackingModelFetcher(),  # type: ignore[arg-type]
        comfy_client=TrackingComfy(),  # type: ignore[arg-type]
        comfy_process=TrackingComfy(),  # type: ignore[arg-type]
        uploader=TrackingUploader(fail=True),  # type: ignore[arg-type]
        callback_client=cb,  # type: ignore[arg-type]
    )
    job = _job(settings)
    record = await runner.run(job, _record(job))
    assert record.status == JobStatus.failed
    assert record.stage == STAGE_UPLOAD
    assert cb.payloads[-1].stage == STAGE_UPLOAD


def test_no_price_fields_in_worker_modules():
    """Guardrail: worker must not implement billing; forbid active charge helpers.

    Mentions inside FORBIDDEN_JOB_FIELDS / rejection messages are allowed.
    """
    root = Path(__file__).resolve().parents[1] / "worker"
    banned_snippets = (
        "def capture_payment",
        "def refund_amount",
        "stripe.",
        "alipay",
        "wechat_pay",
    )
    offenders = []
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for word in banned_snippets:
            if word in text:
                offenders.append(f"{path.name}:{word}")
    # JobCreate / token schemas must reject money fields
    schemas = (root / "api" / "schemas.py").read_text(encoding="utf-8")
    assert "FORBIDDEN_JOB_FIELDS" in schemas
    assert "amount" in schemas and "payment_token" in schemas
    assert offenders == []
