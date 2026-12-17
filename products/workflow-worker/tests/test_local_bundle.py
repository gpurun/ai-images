from __future__ import annotations

from pathlib import Path

import pytest

from worker.workflow.fetcher import WorkflowFetcher


@pytest.mark.asyncio
async def test_local_bundle_fetcher(settings, tmp_path: Path):
    root = tmp_path / "bundles"
    bundle = root / "wf_a" / "1.0.0"
    bundle.mkdir(parents=True)
    (bundle / "workflow.json").write_text('{"1":{"class_type":"KSampler","inputs":{}}}', encoding="utf-8")
    (bundle / "models.json").write_text('{"models":[{"name":"m","target":"diffusion_models/m.safetensors","sources":{}}]}', encoding="utf-8")

    settings = settings.__class__(**{**settings.__dict__, "workflow_bundle_local_dir": str(root), "gpus_external_api_base": ""})
    fetcher = WorkflowFetcher(settings)
    loaded, cached = await fetcher.ensure_bundle("wf_a", "1.0.0")
    assert cached is True
    assert loaded.workflow["1"]["class_type"] == "KSampler"
    manifest = await fetcher.fetch_models_manifest("wf_a", "1.0.0")
    assert manifest[0]["name"] == "m"
    await fetcher.aclose()
