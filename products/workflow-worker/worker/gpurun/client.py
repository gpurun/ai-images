"""Worker -> gpurun HTTP client.

All runtime operations are initiated by the worker. The worker only talks to
gpus (and the object-storage URLs gpus returns); gpus never calls the worker.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from worker.api.schemas import JobCreate
from worker.config import Settings

logger = logging.getLogger(__name__)


class ClaimError(RuntimeError):
    pass


class GpurunClient:
    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self._client = http_client
        self._owns_client = http_client is None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(30.0))
        return self._client

    def _headers(self) -> dict[str, str]:
        headers = {"content-type": "application/json"}
        token = self.settings.worker_credential
        if not token:
            raise ClaimError("WORKFLOW_WORKER_TOKEN is not configured")
        headers["Authorization"] = f"Bearer {token}"
        return headers

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def claim(self) -> JobCreate | None:
        base = self.settings.gpurun_base_url
        if not base:
            raise ClaimError("GPURUN_BASE_URL is not configured")
        payload = {
            "worker_id": self.settings.worker_id,
            "lease_seconds": self.settings.lease_seconds,
        }
        try:
            client = await self._get_client()
            res = await client.post(
                f"{base}/api/internal/workflow-workers/claim",
                headers=self._headers(),
                json=payload,
            )
        except httpx.HTTPError as exc:
            raise ClaimError(f"claim request failed: {exc}") from exc

        if res.status_code == 401:
            raise ClaimError("claim unauthorized: check WORKFLOW_WORKER_TOKEN")
        if res.status_code != 200:
            raise ClaimError(f"claim failed: HTTP {res.status_code} {res.text[:200]}")
        try:
            body = res.json()
        except ValueError as exc:
            raise ClaimError("claim returned invalid json") from exc
        job = body.get("job") if isinstance(body, dict) else None
        if not job:
            return None
        return JobCreate.model_validate(job)

    async def heartbeat(
        self,
        job: JobCreate,
        *,
        stage: str | None = None,
        metrics: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = job.heartbeat_url
        base = self.settings.gpurun_base_url
        if url:
            if url.startswith("/") and base:
                url = f"{base}{url}"
        elif base and job.run_id:
            url = f"{base}/api/internal/workflow-runs/{job.run_id}/heartbeat"
        else:
            raise ClaimError("heartbeat URL is not available")

        payload = {
            "job_id": job.job_id,
            "worker_id": self.settings.worker_id,
            "lease_seconds": self.settings.lease_seconds,
        }
        if stage:
            payload["stage"] = stage
        if metrics:
            payload["metrics"] = metrics

        client = await self._get_client()
        res = await client.post(url, headers=self._headers(), json=payload)
        if res.status_code == 401:
            raise ClaimError("heartbeat unauthorized: check WORKFLOW_WORKER_TOKEN")
        if res.status_code != 200:
            raise ClaimError(f"heartbeat failed: HTTP {res.status_code} {res.text[:200]}")
        body = res.json()
        return body if isinstance(body, dict) else {}
