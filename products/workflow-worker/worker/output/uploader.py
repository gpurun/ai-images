"""Upload job outputs via presigned PUT (zip single PUT)."""

from __future__ import annotations

import logging
import mimetypes
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import httpx

from worker.config import Settings
from worker.util.errors import UploadError

logger = logging.getLogger(__name__)


class ResultUploader:
    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._client = http_client
        self._owns_client = http_client is None

    async def _client_get(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(self.settings.download_timeout_seconds))
        return self._client

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def upload(self, files: list[Path], output_spec: dict[str, Any]) -> dict[str, Any]:
        scheme = str(output_spec.get("scheme") or "presigned_put")
        if scheme == "none":
            return {"scheme": scheme, "files": [str(p) for p in files]}
        if scheme != "presigned_put":
            raise UploadError(f"unsupported output scheme: {scheme}")

        url = output_spec.get("url")
        if not url:
            raise UploadError("output.url is required for presigned_put")
        if not files:
            raise UploadError("no output files to upload")

        archive = self._build_zip(files)
        try:
            await self._put_file(url, archive, content_type="application/zip")
        finally:
            archive.unlink(missing_ok=True)

        return {
            "scheme": scheme,
            "result_path": output_spec.get("result_path") or output_spec.get("object_key"),
            "object_key": output_spec.get("object_key"),
            "primary": "result.zip",
            "files": [str(p) for p in files],
            "archive": {"format": "zip", "filename": "result.zip", "file_count": len(files)},
        }

    def _build_zip(self, files: list[Path]) -> Path:
        fd, name = tempfile.mkstemp(prefix="workflow-result-", suffix=".zip")
        Path(name).unlink(missing_ok=True)  # we'll recreate via ZipFile
        import os
        os.close(fd)
        archive = Path(name)
        used: set[str] = set()
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for path in files:
                if not path.is_file():
                    raise UploadError(f"output file missing: {path}")
                arcname = path.name
                if arcname in used:
                    stem, suffix = path.stem, path.suffix
                    i = 1
                    while arcname in used:
                        arcname = f"{stem}_{i}{suffix}"
                        i += 1
                used.add(arcname)
                zf.write(path, arcname)
        return archive

    async def _put_file(self, url: str, path: Path, *, content_type: str | None = None) -> None:
        if not path.is_file():
            raise UploadError(f"output file missing: {path}")
        content_type = content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        client = await self._client_get()
        data = path.read_bytes()
        resp = await client.put(url, content=data, headers={"Content-Type": content_type})
        if resp.status_code >= 400:
            raise UploadError(f"upload HTTP {resp.status_code}", details={"url": url, "body": resp.text[:300]})
        logger.info("uploaded %s -> %s", path, url)
