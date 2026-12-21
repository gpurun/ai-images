"""Worker-active claim/heartbeat runtime against gpurun (mocked HTTP)."""

from __future__ import annotations

import json
from typing import Any

import asyncio

import httpx
import pytest

from worker.api.auth import sign_job_token
from worker.api.schemas import JobCreate
from worker.config import Settings
from worker.gpurun.client import ClaimError, GpurunClient
from worker.runtime.poller import WorkerPoller

CLAIMS = {
    "job_id": "job_1",
    "run_id": "run_1",
    "workflow_id": "wf_demo",
    "workflow_version": "1.0.0",
    "worker_id": "worker-01",
    "exp": 4102444800,
}


def _job(settings: Settings, *, worker_id: str = "worker-01") -> dict[str, Any]:
    claims = dict(CLAIMS, worker_id=worker_id)
    return {
        "job_id": "job_1",
        "run_id": "run_1",
        "workflow_id": "wf_demo",
        "workflow_version": "1.0.0",
        "workflow_ref": "wf_demo@1.0.0",
        "params": {"prompt": "hi"},
        "output": {"scheme": "presigned_put", "object_key": "workflow-runs/run_1/result.zip"},
        "timeout_seconds": 600,
        "callback_url": "https://gpus.example/internal/workflow-runs/run_1/callback",
        "heartbeat_url": "https://gpus.example/internal/workflow-runs/run_1/heartbeat",
        "lease_expires_at": "2026-01-01T00:01:00Z",
        "worker_id": worker_id,
        "token": sign_job_token(claims, settings.job_token_hmac_secret),
    }


def _client(settings: Settings, handler: Any) -> GpurunClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return GpurunClient(settings, http_client=http)


@pytest.mark.asyncio
async def test_claim_returns_none_when_no_job(settings: Settings):
    seen: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["auth"] = req.headers.get("authorization")
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"ok": True, "job": None})

    client = _client(settings, handler)
    job = await client.claim()
    assert job is None
    assert seen["url"].endswith("/api/internal/workflow-workers/claim")
    assert seen["auth"] == f"Bearer {settings.worker_credential}"
    assert seen["body"]["worker_id"] == settings.worker_id


@pytest.mark.asyncio
async def test_claim_returns_job(settings: Settings):
    client = _client(settings, lambda req: httpx.Response(200, json={"ok": True, "job": _job(settings)}))
    job = await client.claim()
    assert isinstance(job, JobCreate)
    assert job.run_id == "run_1"
    assert job.heartbeat_url and job.heartbeat_url.endswith("/heartbeat")


@pytest.mark.asyncio
async def test_claim_unauthorized(settings: Settings):
    client = _client(settings, lambda req: httpx.Response(401, json={"error": "unauthorized"}))
    with pytest.raises(ClaimError, match="unauthorized"):
        await client.claim()


@pytest.mark.asyncio
async def test_heartbeat_returns_desired_state(settings: Settings):
    seen: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["auth"] = req.headers.get("authorization")
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"ok": True, "desired_state": "cancelled", "lease_expires_at": None})

    client = _client(settings, handler)
    job = JobCreate.model_validate(_job(settings))
    res = await client.heartbeat(job, stage="execute")
    assert res["desired_state"] == "cancelled"
    assert seen["url"].endswith("/workflow-runs/run_1/heartbeat")
    assert seen["auth"] == f"Bearer {settings.worker_credential}"
    assert seen["body"]["worker_id"] == settings.worker_id
    assert seen["body"]["stage"] == "execute"


@pytest.mark.asyncio
async def test_poller_rejects_token_for_another_worker(settings: Settings):
    class FakeClient:
        async def aclose(self) -> None:
            return None

    poller = WorkerPoller(settings, object(), client=FakeClient())  # type: ignore[arg-type]
    poller._accept(JobCreate.model_validate(_job(settings, worker_id="someone-else")))
    assert poller.jobs == {}
    assert poller.active == {}


@pytest.mark.asyncio
async def test_poller_cancels_job_on_heartbeat(settings: Settings):
    class FakeClient:
        async def heartbeat(self, job: JobCreate, **_: Any) -> dict[str, Any]:
            return {"desired_state": "cancelled"}

        async def aclose(self) -> None:
            return None

    class FakeRunner:
        def __init__(self) -> None:
            self.cancelled = False

        async def run(self, job: JobCreate, record: Any) -> None:
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                self.cancelled = True
                raise

    runner = FakeRunner()
    poller = WorkerPoller(settings, runner, client=FakeClient())  # type: ignore[arg-type]

    async def _no_wait(_seconds: float) -> None:
        await asyncio.sleep(0)

    poller._sleep = _no_wait  # type: ignore[method-assign]
    poller._accept(JobCreate.model_validate(_job(settings)))
    task = next(iter(poller.active.values()))
    await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=2.0)
    assert runner.cancelled is True
