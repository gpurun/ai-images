"""Environment configuration for the workflow worker.

Forbidden: payment, price, amount, refund, currency as business dependencies.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache


def _csv(name: str, default: str) -> tuple[str, ...]:
    raw = os.environ.get(name, default)
    return tuple(part.strip() for part in raw.split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    worker_api_host: str = "0.0.0.0"
    worker_api_port: int = 8080
    comfyui_host: str = "127.0.0.1"
    comfyui_port: int = 8188
    comfy_dir: str = "/opt/ComfyUI"
    weights_root: str = "/models"
    model_cache_dir: str = "/var/lib/worker/models"
    workflow_bundle_cache_dir: str = "/var/lib/worker/bundles"
    gpus_external_api_base: str = ""
    worker_credential: str = ""
    job_token_hmac_secret: str = ""
    model_source_order: tuple[str, ...] = ("hf", "modelscope", "oss")
    max_concurrent_jobs: int = 1
    comfy_ready_timeout_seconds: int = 120
    download_timeout_seconds: int = 600
    callback_max_attempts: int = 5
    callback_backoff_base_seconds: float = 1.0

    @property
    def comfyui_base_url(self) -> str:
        return f"http://{self.comfyui_host}:{self.comfyui_port}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        worker_api_host=os.environ.get("WORKER_API_HOST", "0.0.0.0"),
        worker_api_port=int(os.environ.get("WORKER_API_PORT", "8080")),
        comfyui_host=os.environ.get("COMFYUI_HOST", "127.0.0.1"),
        comfyui_port=int(os.environ.get("COMFYUI_PORT", "8188")),
        comfy_dir=os.environ.get("COMFY_DIR", "/opt/ComfyUI"),
        weights_root=os.environ.get("WEIGHTS_ROOT", "/models"),
        model_cache_dir=os.environ.get("MODEL_CACHE_DIR", "/var/lib/worker/models"),
        workflow_bundle_cache_dir=os.environ.get(
            "WORKFLOW_BUNDLE_CACHE_DIR", "/var/lib/worker/bundles"
        ),
        gpus_external_api_base=os.environ.get("GPUS_EXTERNAL_API_BASE", "").rstrip("/"),
        worker_credential=os.environ.get("WORKER_CREDENTIAL", ""),
        job_token_hmac_secret=os.environ.get("JOB_TOKEN_HMAC_SECRET", ""),
        model_source_order=_csv("MODEL_SOURCE_ORDER", "hf,modelscope,oss"),
        max_concurrent_jobs=int(os.environ.get("MAX_CONCURRENT_JOBS", "1")),
        comfy_ready_timeout_seconds=int(
            os.environ.get("COMFY_READY_TIMEOUT_SECONDS", "120")
        ),
        download_timeout_seconds=int(os.environ.get("DOWNLOAD_TIMEOUT_SECONDS", "600")),
        callback_max_attempts=int(os.environ.get("CALLBACK_MAX_ATTEMPTS", "5")),
        callback_backoff_base_seconds=float(
            os.environ.get("CALLBACK_BACKOFF_BASE_SECONDS", "1.0")
        ),
    )


def clear_settings_cache() -> None:
    get_settings.cache_clear()
