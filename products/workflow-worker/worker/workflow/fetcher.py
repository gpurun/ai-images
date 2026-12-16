"""Fetch workflow bundles from apps/gpus external API, then download + verify."""

from __future__ import annotations

import logging
import shutil
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from worker.config import Settings
from worker.util.errors import WorkflowFetchError
from worker.util.hash import sha256_file
from worker.workflow.loader import LoadedBundle, load_bundle

logger = logging.getLogger(__name__)


@dataclass
class BundleMeta:
    workflow_id: str
    version: str
    download_url: str
    sha256: str | None = None
    size_bytes: int | None = None
    raw: dict[str, Any] | None = None


class WorkflowFetcher:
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
                timeout=httpx.Timeout(self.settings.download_timeout_seconds),
                follow_redirects=True,
            )
        return self._client

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    def _auth_headers(self) -> dict[str, str]:
        if not self.settings.worker_credential:
            return {}
        return {"Authorization": f"Bearer {self.settings.worker_credential}"}

    def bundle_dir(self, workflow_id: str, version: str) -> Path:
        return Path(self.settings.workflow_bundle_cache_dir) / workflow_id / version

    def marker_path(self, workflow_id: str, version: str) -> Path:
        return self.bundle_dir(workflow_id, version) / ".ready"

    async def fetch_bundle_meta(self, workflow_id: str, version: str) -> BundleMeta:
        base = self.settings.gpus_external_api_base
        if not base:
            raise WorkflowFetchError("GPUS_EXTERNAL_API_BASE is not configured")
        url = f"{base}/api/internal/workflow-bundles/{workflow_id}/{version}"
        client = await self._client_get()
        resp = await client.get(url, headers=self._auth_headers())
        if resp.status_code >= 400:
            raise WorkflowFetchError(
                f"bundle meta HTTP {resp.status_code}",
                details={"url": url, "body": resp.text[:500]},
            )
        data = resp.json()
        download_url = (
            data.get("download_url")
            or data.get("url")
            or (data.get("bundle") or {}).get("download_url")
        )
        if not download_url:
            raise WorkflowFetchError("bundle meta missing download_url", details=data)
        return BundleMeta(
            workflow_id=workflow_id,
            version=version,
            download_url=download_url,
            sha256=data.get("sha256") or (data.get("bundle") or {}).get("sha256"),
            size_bytes=data.get("size_bytes"),
            raw=data,
        )

    async def fetch_models_manifest(
        self, workflow_id: str, version: str
    ) -> list[dict[str, Any]]:
        base = self.settings.gpus_external_api_base
        if not base:
            raise WorkflowFetchError("GPUS_EXTERNAL_API_BASE is not configured")
        url = f"{base}/api/internal/workflow-bundles/{workflow_id}/{version}/models"
        client = await self._client_get()
        resp = await client.get(url, headers=self._auth_headers())
        if resp.status_code >= 400:
            raise WorkflowFetchError(
                f"models manifest HTTP {resp.status_code}",
                details={"url": url, "body": resp.text[:500]},
            )
        data = resp.json()
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            models = data.get("models")
            if isinstance(models, list):
                return models
            files = data.get("files")
            if isinstance(files, list):
                return files
        raise WorkflowFetchError("unexpected models manifest shape", details=data)

    async def ensure_bundle(
        self,
        workflow_id: str,
        version: str,
        *,
        expected_sha256: str | None = None,
    ) -> tuple[LoadedBundle, bool]:
        dest = self.bundle_dir(workflow_id, version)
        marker = self.marker_path(workflow_id, version)
        if marker.is_file() and dest.is_dir():
            try:
                loaded = load_bundle(dest)
                return loaded, True
            except Exception:  # noqa: BLE001 — re-download if corrupt
                logger.warning("corrupt bundle cache for %s@%s; re-fetching", workflow_id, version)
                shutil.rmtree(dest, ignore_errors=True)

        meta = await self.fetch_bundle_meta(workflow_id, version)
        sha = expected_sha256 or meta.sha256
        dest.mkdir(parents=True, exist_ok=True)
        archive = dest / "bundle.download"
        try:
            await self._download(meta.download_url, archive)
            if sha:
                actual = sha256_file(archive)
                if actual != sha:
                    raise WorkflowFetchError(
                        "bundle sha256 mismatch",
                        details={"expected": sha, "actual": actual},
                    )
            self._extract(archive, dest)
            archive.unlink(missing_ok=True)
            marker.write_text("ok\n", encoding="utf-8")
            loaded = load_bundle(dest)
            return loaded, False
        except Exception:
            if archive.exists():
                archive.unlink(missing_ok=True)
            raise

    async def _download(self, url: str, dest: Path) -> None:
        client = await self._client_get()
        tmp = dest.with_suffix(dest.suffix + ".part")
        try:
            async with client.stream("GET", url) as resp:
                if resp.status_code >= 400:
                    raise WorkflowFetchError(
                        f"bundle download HTTP {resp.status_code}",
                        details={"url": url},
                    )
                with open(tmp, "wb") as fh:
                    async for chunk in resp.aiter_bytes():
                        fh.write(chunk)
            tmp.replace(dest)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

    def _extract(self, archive: Path, dest: Path) -> None:
        name = archive.name.lower()
        # Peek magic
        with open(archive, "rb") as fh:
            magic = fh.read(4)
        try:
            if magic[:2] == b"PK" or name.endswith(".zip"):
                with zipfile.ZipFile(archive) as zf:
                    zf.extractall(dest)
                return
            if tarfile.is_tarfile(archive):
                with tarfile.open(archive) as tf:
                    tf.extractall(dest)
                return
            # Plain workflow.json payload
            if magic[:1] == b"{" or magic[:1] == b"[":
                (dest / "workflow.json").write_bytes(archive.read_bytes())
                return
        except Exception as exc:
            raise WorkflowFetchError(f"failed to extract bundle: {exc}") from exc
        raise WorkflowFetchError("unsupported bundle archive format")
