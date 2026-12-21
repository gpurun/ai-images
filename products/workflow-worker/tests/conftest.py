"""Pytest fixtures for workflow-worker unit tests (no GPU)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from worker.config import Settings, clear_settings_cache


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    clear_settings_cache()
    return Settings(
        worker_api_port=8080,
        comfyui_port=8188,
        weights_root=str(tmp_path / "models"),
        model_cache_dir=str(tmp_path / "model-cache"),
        workflow_bundle_cache_dir=str(tmp_path / "bundles"),
        gpus_external_api_base="https://gpus.example.internal",
        worker_credential="worker-secret",
        job_token_hmac_secret="hmac-test-secret",
        worker_id="worker-01",
        poll_interval_seconds=0.01,
        lease_seconds=60,
        model_source_order=("hf", "modelscope", "oss"),
        max_concurrent_jobs=1,
        download_timeout_seconds=30,
        callback_max_attempts=3,
        callback_backoff_base_seconds=0.01,
    )
