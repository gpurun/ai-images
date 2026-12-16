import os
from pathlib import Path

import pytest

from worker.bootstrap_template import _comfy_workflows_dir, bootstrap_bound_workflow
from worker.config import Settings


@pytest.mark.asyncio
async def test_bootstrap_skips_without_workflow_id(tmp_path, monkeypatch):
    monkeypatch.delenv("WORKFLOW_ID", raising=False)
    settings = Settings(gpus_external_api_base="http://example.invalid")
    assert await bootstrap_bound_workflow(settings) is None


def test_comfy_workflows_dir_creates(tmp_path, monkeypatch):
    monkeypatch.setenv("COMFYUI_DIR", str(tmp_path))
    d = _comfy_workflows_dir()
    assert d.is_dir()
    assert d.name == "workflows"
