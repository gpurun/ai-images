"""Environment configuration for the workflow worker.

Forbidden: payment, price, amount, refund, currency as business dependencies.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    worker_api_host: str = "0.0.0.0"
    worker_api_port: int = 8080
    comfyui_host: str = "127.0.0.1"
    comfyui_port: int = 8188
    comfy_dir: str = "/opt/ComfyUI"
    weights_root: str = "/models"
    model_cache_dir: str = "/var/lib/worker/models"
    workflow_bundle_cache_dir: str = "/var/lib/worker/bundles"
    workflow_bundle_local_dir: str = ""
    gpus_external_api_base: str = Field(default="", validation_alias=AliasChoices("GPUS_EXTERNAL_API_BASE", "gpus_external_api_base"))
    worker_credential: str = Field(default="", validation_alias=AliasChoices("WORKFLOW_WORKER_CREDENTIAL", "worker_credential"))
    job_token_hmac_secret: str = Field(default="", validation_alias=AliasChoices("WORKFLOW_JOB_HMAC_SECRET", "job_token_hmac_secret"))
    model_source_order_raw: str = Field(
        default="hf,modelscope,oss",
        validation_alias=AliasChoices("MODEL_SOURCE_ORDER", "model_source_order_raw", "model_source_order"),
    )
    max_concurrent_jobs: int = 1
    comfy_ready_timeout_seconds: int = 120
    download_timeout_seconds: int = 600
    callback_max_attempts: int = 5
    callback_backoff_base_seconds: float = 1.0
    database_url: str = "sqlite+aiosqlite:////var/lib/worker/worker.db"

    @model_validator(mode="before")
    @classmethod
    def _normalize_model_source_order(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for key in ("model_source_order", "MODEL_SOURCE_ORDER", "model_source_order_raw"):
                if key in data and not isinstance(data[key], str):
                    v = data[key]
                    if isinstance(v, (list, tuple)):
                        data[key] = ",".join(str(x) for x in v)
        return data

    @property
    def comfyui_base_url(self) -> str:
        return f"http://{self.comfyui_host}:{self.comfyui_port}"

    @property
    def model_source_order(self) -> tuple[str, ...]:
        raw = self.model_source_order_raw or "hf,modelscope,oss"
        parts = tuple(part.strip() for part in str(raw).split(",") if part.strip())
        return parts or ("hf", "modelscope", "oss")

    def ensure_local_dirs(self) -> None:
        for path in (self.weights_root, self.model_cache_dir, self.workflow_bundle_cache_dir):
            Path(path).mkdir(parents=True, exist_ok=True)
        if self.database_url.startswith("sqlite+aiosqlite:///"):
            db_path = self.database_url[len("sqlite+aiosqlite:///") :]
            if db_path and db_path != ":memory:":
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
