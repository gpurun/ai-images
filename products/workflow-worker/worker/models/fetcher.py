"""Download model files with HF → ModelScope → OSS fallback.

Public ModelScope models use official HTTP download URLs without auth.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from worker.config import Settings
from worker.models.cache import ModelCache
from worker.util.errors import ModelFetchError
from worker.util.hash import sha256_file

logger = logging.getLogger(__name__)

DEFAULT_SOURCE_ORDER = ("hf", "modelscope", "oss")


@dataclass
class ModelSource:
    kind: str
    # Common optional fields across sources
    url: str | None = None
    repo_id: str | None = None
    revision: str | None = None
    path: str | None = None  # file path inside repo
    # OSS / direct
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class ModelFileSpec:
    name: str
    target: str
    sha256: str | None = None
    size_bytes: int | None = None
    sources: dict[str, ModelSource] = field(default_factory=dict)


def parse_model_file_spec(raw: dict[str, Any]) -> ModelFileSpec:
    sources_raw = raw.get("sources") or {}
    sources: dict[str, ModelSource] = {}
    for kind, cand in sources_raw.items():
        if cand is None:
            continue
        if isinstance(cand, str):
            sources[kind] = ModelSource(kind=kind, url=cand)
            continue
        if not isinstance(cand, dict):
            continue
        sources[kind] = ModelSource(
            kind=kind,
            url=cand.get("url"),
            repo_id=cand.get("repo_id") or cand.get("repo"),
            revision=cand.get("revision") or cand.get("rev") or "main",
            path=cand.get("path") or cand.get("filename") or cand.get("file"),
            headers=dict(cand.get("headers") or {}),
        )
    # Back-compat: flat uri fields
    if not sources:
        for kind, key in (("hf", "hf_uri"), ("modelscope", "modelscope_uri"), ("oss", "oss_uri"), ("oss", "uri")):
            if key in raw and raw[key]:
                sources[kind] = ModelSource(kind=kind, url=str(raw[key]), repo_id=str(raw[key]))
    return ModelFileSpec(
        name=str(raw.get("name") or raw.get("id") or "model"),
        target=str(raw["target"]),
        sha256=raw.get("sha256"),
        size_bytes=raw.get("size_bytes"),
        sources=sources,
    )


def resolve_source_order(settings: Settings | None = None) -> tuple[str, ...]:
    if settings is None:
        return DEFAULT_SOURCE_ORDER
    order = settings.model_source_order or DEFAULT_SOURCE_ORDER
    # Keep only known kinds, preserve configured order
    known = {"hf", "modelscope", "oss"}
    filtered = tuple(s for s in order if s in known)
    return filtered or DEFAULT_SOURCE_ORDER


def modelscope_http_url(repo_id: str, path: str, revision: str = "master") -> str:
    """Official ModelScope raw download URL for public models (no auth)."""
    # https://www.modelscope.cn/models/{repo}/resolve/{revision}/{path}
    return (
        f"https://www.modelscope.cn/models/{quote(repo_id, safe='/')}"
        f"/resolve/{quote(revision, safe='')}/{quote(path, safe='/')}"
    )


class ModelFetcher:
    def __init__(
        self,
        settings: Settings,
        cache: ModelCache | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self.cache = cache or ModelCache(settings.model_cache_dir)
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

    def _validate_target(self, target: str) -> Path:
        weights = Path(self.settings.weights_root).resolve()
        dest = Path(target)
        if not dest.is_absolute():
            dest = weights / dest
        dest = dest.resolve()
        try:
            dest.relative_to(weights)
        except ValueError as exc:
            raise ModelFetchError(
                f"target escapes WEIGHTS_ROOT: {target}",
                details={"target": target, "weights_root": str(weights)},
            ) from exc
        return dest

    async def fetch_all(self, specs: list[ModelFileSpec]) -> list[Path]:
        paths: list[Path] = []
        for spec in specs:
            paths.append(await self.fetch_one(spec))
        return paths

    async def fetch_one(self, spec: ModelFileSpec) -> Path:
        dest = self._validate_target(spec.target)
        cache_key = spec.sha256 or f"{spec.name}:{spec.target}"
        async with self.cache.exclusive(cache_key):
            if self.cache.has_valid(dest, spec.sha256):
                logger.info(
                    "model_cache_hit",
                    extra={"name": spec.name, "target": str(dest), "sha256": spec.sha256},
                )
                return dest

            if spec.sha256:
                cached = self.cache.path_for_sha256(spec.sha256)
                if self.cache.has_valid(cached, spec.sha256):
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if dest.exists() or dest.is_symlink():
                        dest.unlink()
                    dest.symlink_to(cached)
                    return dest

            errors: list[tuple[str, str]] = []
            for source_kind in resolve_source_order(self.settings):
                cand = spec.sources.get(source_kind)
                if cand is None:
                    continue
                try:
                    await self._download_from_source(cand, dest, spec)
                    return dest
                except Exception as exc:  # noqa: BLE001 — collect and continue
                    logger.warning(
                        "model_source_failed name=%s source=%s err=%s",
                        spec.name,
                        source_kind,
                        exc,
                    )
                    errors.append((source_kind, str(exc)))
                    continue
            raise ModelFetchError(
                f"all sources failed for model {spec.name}",
                name=spec.name,
                errors=errors,
            )

    async def _download_from_source(
        self, source: ModelSource, dest: Path, spec: ModelFileSpec
    ) -> None:
        url = await self._resolve_url(source)
        tmp = self.cache.make_temp(dest)
        try:
            client = await self._client_get()
            headers = dict(source.headers)
            async with client.stream("GET", url, headers=headers) as resp:
                if resp.status_code >= 400:
                    raise ModelFetchError(
                        f"{source.kind} HTTP {resp.status_code} for {spec.name}",
                        name=spec.name,
                        details={"url": url, "status": resp.status_code},
                    )
                with open(tmp, "wb") as fh:
                    async for chunk in resp.aiter_bytes():
                        fh.write(chunk)
            if spec.sha256:
                actual = sha256_file(tmp)
                if actual != spec.sha256:
                    raise ModelFetchError(
                        f"sha256 mismatch for {spec.name}",
                        name=spec.name,
                        details={"expected": spec.sha256, "actual": actual},
                    )
                sha_path = self.cache.path_for_sha256(spec.sha256)
                if not sha_path.exists():
                    sha_path.parent.mkdir(parents=True, exist_ok=True)
                    # copy into content-addressed store then link
                    import shutil

                    shutil.copy2(tmp, sha_path)
            self.cache.atomic_install(tmp, dest)
            logger.info(
                "model_downloaded name=%s source=%s target=%s",
                spec.name,
                source.kind,
                dest,
            )
        except Exception:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
            raise

    async def _resolve_url(self, source: ModelSource) -> str:
        if source.url:
            return source.url
        if source.kind == "hf":
            if not source.repo_id or not source.path:
                raise ModelFetchError("hf source requires repo_id and path")
            # Prefer huggingface_hub when available
            try:
                from huggingface_hub import hf_hub_url

                return hf_hub_url(
                    repo_id=source.repo_id,
                    filename=source.path,
                    revision=source.revision or "main",
                )
            except Exception:
                rev = source.revision or "main"
                return (
                    f"https://huggingface.co/{source.repo_id}/resolve/{rev}/{source.path}"
                )
        if source.kind == "modelscope":
            if not source.repo_id or not source.path:
                raise ModelFetchError("modelscope source requires repo_id and path")
            return modelscope_http_url(
                source.repo_id, source.path, source.revision or "master"
            )
        if source.kind == "oss":
            raise ModelFetchError("oss source requires url (presigned)")
        raise ModelFetchError(f"unknown source kind: {source.kind}")
