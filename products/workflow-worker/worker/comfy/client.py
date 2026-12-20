"""HTTP client for local ComfyUI prompt / history APIs."""

from __future__ import annotations

import asyncio
import logging
import uuid
from pathlib import Path
from typing import Any

import httpx

from worker.config import Settings
from worker.util.errors import ExecuteError

logger = logging.getLogger(__name__)


class ComfyClient:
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
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(60.0))
        return self._client

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def base_url(self) -> str:
        return self.settings.comfyui_base_url

    async def queue_prompt(
        self, workflow: dict[str, Any], *, client_id: str | None = None
    ) -> str:
        cid = client_id or str(uuid.uuid4())
        payload = {"prompt": workflow, "client_id": cid}
        client = await self._client_get()
        resp = await client.post(f"{self.base_url}/prompt", json=payload)
        if resp.status_code >= 400:
            raise ExecuteError(
                f"ComfyUI /prompt HTTP {resp.status_code}",
                details={"body": resp.text[:1000]},
            )
        data = resp.json()
        prompt_id = data.get("prompt_id")
        if not prompt_id:
            # Some builds return node errors
            if data.get("node_errors"):
                raise ExecuteError("ComfyUI rejected prompt", details=data.get("node_errors"))
            raise ExecuteError("ComfyUI /prompt missing prompt_id", details=data)
        return str(prompt_id)

    async def get_history(self, prompt_id: str) -> dict[str, Any] | None:
        client = await self._client_get()
        resp = await client.get(f"{self.base_url}/history/{prompt_id}")
        if resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            raise ExecuteError(
                f"ComfyUI /history HTTP {resp.status_code}",
                details={"body": resp.text[:500]},
            )
        data = resp.json()
        if isinstance(data, dict):
            return data.get(prompt_id) or data
        return None

    async def wait_history(
        self,
        prompt_id: str,
        *,
        timeout_seconds: float,
        poll_interval: float = 1.0,
    ) -> dict[str, Any]:
        deadline = asyncio.get_event_loop().time() + timeout_seconds
        while asyncio.get_event_loop().time() < deadline:
            hist = await self.get_history(prompt_id)
            if hist and (hist.get("outputs") is not None or hist.get("status")):
                status = hist.get("status") or {}
                if isinstance(status, dict) and status.get("status_str") == "error":
                    raise ExecuteError("ComfyUI execution error", details=status)
                if hist.get("outputs") is not None:
                    return hist
            await asyncio.sleep(poll_interval)
        raise ExecuteError(
            f"ComfyUI prompt {prompt_id} timed out after {timeout_seconds}s"
        )

    async def collect_output_files(self, history: dict[str, Any]) -> list[Path]:
        """Resolve output images/videos from history to local paths under ComfyUI output."""
        outputs = history.get("outputs") or {}
        files: list[Path] = []
        output_root = Path(self.settings.comfy_dir) / "output"
        for _node_id, node_out in outputs.items():
            if not isinstance(node_out, dict):
                continue
            for key in ("images", "gifs", "videos", "files"):
                for item in node_out.get(key) or []:
                    if not isinstance(item, dict):
                        continue
                    filename = item.get("filename")
                    subfolder = item.get("subfolder") or ""
                    if not filename:
                        continue
                    path = output_root / subfolder / filename
                    files.append(path)
        return files

    async def interrupt(self, prompt_id: str | None = None) -> None:
        """Best-effort interrupt of running prompt."""
        client = await self._client_get()
        payload = {"prompt_id": prompt_id} if prompt_id else None
        try:
            resp = await client.post(f"{self.base_url}/interrupt", json=payload)
            if resp.status_code < 400:
                return
        except Exception:  # noqa: BLE001
            pass
        if prompt_id:
            try:
                await client.post(f"{self.base_url}/queue", json={"delete": [prompt_id]})
            except Exception:  # noqa: BLE001
                return
