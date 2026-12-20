"""Fetch workflow bundles from apps/gpus external API, then download + verify.

Also supports local bundle directories for offline/dev mode (WD261202 converted bundles).
"""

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

    def local_bundle_dir(self, workflow_id: str, version: str) -> Path | None:
        root = (self.settings.workflow_bundle_local_dir or "").strip()
        if not root:
            return None
        base = Path(root)
        # index.json maps workflow_id to an English-only slug directory
        index_path = base / "index.json"
        if index_path.is_file():
            try:
                import json
                index = json.loads(index_path.read_text(encoding="utf-8"))
                for item in index.get("bundles", []):
                    if str(item.get("workflow_id")) != workflow_id:
                        continue
                    rel = str(item.get("path") or "")
                    candidate = base / rel if rel else base / str(item.get("slug") or workflow_id) / version
                    if candidate.is_dir():
                        return candidate
            except (OSError, ValueError, TypeError) as exc:
                logger.debug("invalid local bundle index %s: %s", index_path, exc)
        # standard layout: <root>/<workflow_id>/<version>/
        candidate = base / workflow_id / version
        if candidate.is_dir():
            return candidate
        # workflow_id dir
        candidate2 = base / workflow_id
        if candidate2.is_dir() and (candidate2 / "workflow.json").is_file():
            return candidate2
        # the root itself is a bundle dir (per-workflow product bundle)
        if (base / "workflow.json").is_file():
            # optional id match via bundle.json/manifest.json
            for meta_name in ("bundle.json", "manifest.json"):
                mp = base / meta_name
                if mp.is_file():
                    try:
                        import json
                        meta = json.loads(mp.read_text(encoding="utf-8"))
                        mid = str(meta.get("workflow_id") or "")
                        mver = str(meta.get("version") or "")
                        if mid and mid != workflow_id:
                            break
                        if mver and mver != version:
                            break
                    except (OSError, ValueError, TypeError) as exc:
                        logger.debug("invalid bundle manifest %s: %s", mp, exc)
            return base
        return None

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
        local = self.local_bundle_dir(workflow_id, version)
        if local is not None:
            return self._read_local_models(local)

        base = self.settings.gpus_external_api_base
        if not base:
            # no API configured; fall back to cached/local manifest if present
            cached = self.bundle_dir(workflow_id, version)
            if cached.is_dir():
                return self._read_local_models(cached)
            return []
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

    def _read_local_models(self, bundle_dir: Path) -> list[dict[str, Any]]:
        import json

        models_path = bundle_dir / "models.json"
        if not models_path.is_file():
            return []
        raw = json.loads(models_path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return raw
        if isinstance(raw, dict):
            models = raw.get("models")
            if isinstance(models, list):
                return models
            files = raw.get("files")
            if isinstance(files, list):
                return files
        return []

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

        local = self.local_bundle_dir(workflow_id, version)
        if local is not None:
            loaded = load_bundle(local)
            logger.info("using local bundle workflow=%s version=%s path=%s", workflow_id, version, local)
            return loaded, True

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
                    self._safe_zip_extract(zf, dest)
                return
            if tarfile.is_tarfile(archive):
                with tarfile.open(archive) as tf:
                    self._safe_tar_extract(tf, dest)
                return
            # Plain workflow.json payload
            if magic[:1] == b"{" or magic[:1] == b"[":
                (dest / "workflow.json").write_bytes(archive.read_bytes())
                return
        except WorkflowFetchError:
            raise
        except Exception as exc:
            raise WorkflowFetchError(f"failed to extract bundle: {exc}") from exc
        raise WorkflowFetchError("unsupported bundle archive format")

    def _safe_tar_extract(self, tf: tarfile.TarFile, dest: Path) -> None:
        dest_resolved = dest.resolve()
        for member in tf.getmembers():
            member_path = (dest_resolved / member.name).resolve()
            try:
                member_path.relative_to(dest_resolved)
            except ValueError as exc:
                raise WorkflowFetchError(f"unsafe path in bundle archive: {member.name}") from exc
        tf.extractall(dest)

    def _safe_zip_extract(self, zf: zipfile.ZipFile, dest: Path) -> None:
        dest_resolved = dest.resolve()
        for name in zf.namelist():
            member_path = (dest_resolved / name).resolve()
            try:
                member_path.relative_to(dest_resolved)
            except ValueError as exc:
                raise WorkflowFetchError(f"unsafe path in bundle archive: {name}") from exc
        zf.extractall(dest)
