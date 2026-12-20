"""POST run status to gpurun with exponential backoff."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging

import httpx

from worker.api.schemas import CallbackPayload
from worker.config import Settings

logger = logging.getLogger(__name__)


class CallbackClient:
    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self._client = http_client
        self._owns_client = http_client is None

    async def _client_get(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(30.0))
        return self._client

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    def _auth_headers(self, body: bytes) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self.settings.worker_credential:
            headers["Authorization"] = f"Bearer {self.settings.worker_credential}"
        if self.settings.job_token_hmac_secret:
            headers["x-workflow-signature"] = hmac.new(
                self.settings.job_token_hmac_secret.encode("utf-8"), body, hashlib.sha256
            ).hexdigest()
        return headers

    def resolve_url(self, run_id: str, override: str | None = None) -> str:
        if override:
            return override
        base = self.settings.gpus_external_api_base
        if not base:
            raise RuntimeError("GPUS_EXTERNAL_API_BASE is not configured")
        return f"{base}/api/internal/workflow-runs/{run_id}/callback"

    async def send(self, payload: CallbackPayload, *, callback_url: str | None = None) -> bool:
        url = self.resolve_url(payload.run_id, callback_url)
        raw = json.dumps(payload.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        client = await self._client_get()
        attempts = self.settings.callback_max_attempts
        base_backoff = self.settings.callback_backoff_base_seconds
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                resp = await client.post(url, content=raw, headers={"content-type": "application/json", **self._auth_headers(raw)})
                if resp.status_code < 400:
                    logger.info("callback_ok run_id=%s status=%s attempt=%s", payload.run_id, payload.status, attempt)
                    return True
                last_error = RuntimeError(f"callback HTTP {resp.status_code}: {resp.text[:200]}")
            except Exception as exc:  # noqa: BLE001
                last_error = exc
            sleep_for = base_backoff * (2 ** (attempt - 1))
            logger.warning("callback_retry run_id=%s attempt=%s err=%s sleep=%.1f", payload.run_id, attempt, last_error, sleep_for)
            await asyncio.sleep(sleep_for)
        logger.error("callback_failed run_id=%s err=%s", payload.run_id, last_error)
        return False
