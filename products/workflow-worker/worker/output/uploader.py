"""Upload job outputs via presigned PUT or external URL."""

from __future__ import annotations

import logging
import mimetypes
from pathlib import Path
from typing import Any

import httpx

from worker.config import Settings
from worker.util.errors import UploadError

logger = logging.getLogger(__name__)


class ResultUploader:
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
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.download_timeout_seconds)
            )
        return self._client

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def upload(
        self, files: list[Path], output_spec: dict[str, Any]
    ) -> dict[str, Any]:
        scheme = str(output_spec.get("scheme") or "presigned_put")
        if scheme == "presigned_put":
            url = output_spec.get("url")
            if not url:
                raise UploadError("output.url is required for presigned_put")
            if not files:
                raise UploadError("no output files to upload")
            # Upload the first (primary) file to the given URL; extras listed in meta
            primary = files[0]
            await self._put_file(url, primary)
            return {
                "scheme": scheme,
                "uploaded": [str(p) for p in files],
                "primary": primary.name,
                "result_path": output_spec.get("result_path"),
            }
        if scheme == "none":
            return {"scheme": scheme, "files": [str(p) for p in files]}
        raise UploadError(f"unsupported output scheme: {scheme}")

    async def _put_file(self, url: str, path: Path) -> None:
        if not path.is_file():
            raise UploadError(f"output file missing: {path}")
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        client = await self._client_get()
        data = path.read_bytes()
        resp = await client.put(url, content=data, headers={"Content-Type": content_type})
        if resp.status_code >= 400:
            raise UploadError(
                f"upload HTTP {resp.status_code}",
                details={"url": url, "body": resp.text[:300]},
            )
        logger.info("uploaded %s -> %s", path, url)
