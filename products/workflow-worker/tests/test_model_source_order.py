"""Model source fallback order: HF → ModelScope → OSS."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
import respx

from worker.models.fetcher import (
    ModelFetcher,
    ModelFileSpec,
    ModelSource,
    modelscope_http_url,
    parse_model_file_spec,
    resolve_source_order,
)
from worker.util.errors import ModelFetchError
from worker.util.hash import sha256_bytes


def test_default_source_order(settings):
    assert resolve_source_order(settings) == ("hf", "modelscope", "oss")


def test_modelscope_http_url_public():
    url = modelscope_http_url("org/model", "weights/a.safetensors", "master")
    assert url.startswith("https://www.modelscope.cn/models/org/model/resolve/master/")
    assert "weights/a.safetensors" in url


def test_parse_sources_dict():
    spec = parse_model_file_spec(
        {
            "name": "ckpt",
            "target": "checkpoints/a.safetensors",
            "sha256": "abc",
            "sources": {
                "hf": {"repo_id": "org/m", "path": "a.safetensors"},
                "modelscope": {"repo_id": "org/m", "path": "a.safetensors"},
                "oss": {"url": "https://oss.example/a.safetensors"},
            },
        }
    )
    assert set(spec.sources) == {"hf", "modelscope", "oss"}


@pytest.mark.asyncio
@respx.mock
async def test_falls_back_hf_to_modelscope(settings, tmp_path: Path):
    settings = settings
    (tmp_path / "models").mkdir()
    content = b"model-bytes-v1"
    digest = sha256_bytes(content)

    # HF fails
    respx.get(url__regex=r"https://huggingface\.co/.*").mock(
        return_value=httpx.Response(404, text="missing")
    )
    # ModelScope succeeds
    ms_url = modelscope_http_url("org/m", "a.safetensors", "master")
    respx.get(ms_url).mock(return_value=httpx.Response(200, content=content))

    fetcher = ModelFetcher(settings)
    spec = ModelFileSpec(
        name="ckpt",
        target="checkpoints/a.safetensors",
        sha256=digest,
        sources={
            "hf": ModelSource(kind="hf", repo_id="org/m", path="a.safetensors"),
            "modelscope": ModelSource(
                kind="modelscope", repo_id="org/m", path="a.safetensors"
            ),
            "oss": ModelSource(kind="oss", url="https://oss.example/a.safetensors"),
        },
    )
    path = await fetcher.fetch_one(spec)
    assert path.is_file()
    assert path.read_bytes() == content
    # OSS should not have been called
    assert respx.calls.call_count == 2  # hf + modelscope
    await fetcher.aclose()


@pytest.mark.asyncio
@respx.mock
async def test_falls_back_to_oss_last(settings):
    content = b"from-oss"
    digest = sha256_bytes(content)
    respx.get(url__regex=r"https://huggingface\.co/.*").mock(
        return_value=httpx.Response(500, text="err")
    )
    respx.get(url__regex=r"https://www\.modelscope\.cn/.*").mock(
        return_value=httpx.Response(404, text="no")
    )
    respx.get("https://oss.example/a.safetensors").mock(
        return_value=httpx.Response(200, content=content)
    )

    fetcher = ModelFetcher(settings)
    spec = ModelFileSpec(
        name="ckpt",
        target="checkpoints/a.safetensors",
        sha256=digest,
        sources={
            "hf": ModelSource(kind="hf", repo_id="org/m", path="a.safetensors"),
            "modelscope": ModelSource(
                kind="modelscope", repo_id="org/m", path="a.safetensors"
            ),
            "oss": ModelSource(kind="oss", url="https://oss.example/a.safetensors"),
        },
    )
    path = await fetcher.fetch_one(spec)
    assert path.read_bytes() == content
    await fetcher.aclose()


@pytest.mark.asyncio
@respx.mock
async def test_all_sources_fail(settings):
    respx.get(url__regex=r".*").mock(return_value=httpx.Response(404, text="no"))
    fetcher = ModelFetcher(settings)
    spec = ModelFileSpec(
        name="ckpt",
        target="checkpoints/a.safetensors",
        sources={
            "hf": ModelSource(kind="hf", repo_id="org/m", path="a.safetensors"),
            "modelscope": ModelSource(
                kind="modelscope", repo_id="org/m", path="a.safetensors"
            ),
            "oss": ModelSource(kind="oss", url="https://oss.example/a.safetensors"),
        },
    )
    with pytest.raises(ModelFetchError) as ei:
        await fetcher.fetch_one(spec)
    assert ei.value.stage == "model_fetch"
    assert len(ei.value.source_errors) >= 1
    await fetcher.aclose()


@pytest.mark.asyncio
async def test_skips_missing_source_kinds_in_order(settings):
    """If HF candidate absent, start at ModelScope without attempting HF."""
    content = b"ms-only"
    digest = sha256_bytes(content)
    attempted: list[str] = []

    fetcher = ModelFetcher(settings)

    async def fake_download(source, dest, spec):  # noqa: ANN001
        attempted.append(source.kind)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)

    fetcher._download_from_source = fake_download  # type: ignore[method-assign]
    spec = ModelFileSpec(
        name="ckpt",
        target="checkpoints/a.safetensors",
        sha256=digest,
        sources={
            "modelscope": ModelSource(
                kind="modelscope", repo_id="org/m", path="a.safetensors"
            ),
            "oss": ModelSource(kind="oss", url="https://oss.example/a.safetensors"),
        },
    )
    await fetcher.fetch_one(spec)
    assert attempted == ["modelscope"]
    await fetcher.aclose()
