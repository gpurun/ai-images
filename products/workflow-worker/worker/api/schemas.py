"""Pydantic schemas for the internal Worker API.

Explicitly forbids price/payment fields on job tokens and create payloads.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

FORBIDDEN_JOB_FIELDS = frozenset(
    {
        "amount",
        "price",
        "currency",
        "refund",
        "quote_id",
        "payment_token",
        "billing",
        "unit_price",
        "total_price",
    }
)


class JobStatus(str, Enum):
    queued = "queued"
    downloading_workflow = "downloading_workflow"
    downloading_models = "downloading_models"
    running = "running"
    uploading = "uploading"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


class OutputSpec(BaseModel):
    model_config = ConfigDict(extra="allow")

    scheme: str = Field(
        default="presigned_put",
        description="Upload scheme, e.g. presigned_put",
    )
    url: str | None = None
    result_path: str | None = None


class JobCreate(BaseModel):
    """Signed job create payload. Must not contain price/payment fields."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    run_id: str
    workflow_id: str
    workflow_version: str
    workflow_ref: str = Field(
        description="Logical reference; download URLs come from external API"
    )
    params: dict[str, Any] = Field(default_factory=dict)
    output: OutputSpec | dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: int = Field(default=900, ge=1)
    callback_url: str | None = None
    heartbeat_url: str | None = None
    lease_expires_at: str | None = None
    worker_job_id: str | None = None
    worker_id: str | None = None
    token: str = Field(description="HMAC-signed job token")

    @model_validator(mode="before")
    @classmethod
    def reject_forbidden_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            hit = sorted(FORBIDDEN_JOB_FIELDS.intersection(data.keys()))
            if hit:
                raise ValueError(
                    f"job payload must not include price/payment fields: {', '.join(hit)}"
                )
        return data


class JobTokenClaims(BaseModel):
    """Claims embedded in the HMAC job token. No money fields allowed."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    run_id: str
    workflow_id: str
    workflow_version: str
    exp: int | None = None
    iat: int | None = None
    worker_id: str | None = None
    nonce: str | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_forbidden_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            hit = sorted(FORBIDDEN_JOB_FIELDS.intersection(data.keys()))
            if hit:
                raise ValueError(
                    f"job token must not include price/payment fields: {', '.join(hit)}"
                )
        return data


class JobError(BaseModel):
    code: str
    message: str
    stage: str | None = None
    details: Any = None


class JobRecord(BaseModel):
    job_id: str
    run_id: str
    workflow_id: str
    workflow_version: str
    status: JobStatus
    stage: str | None = None
    error: JobError | None = None
    output: dict[str, Any] | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    comfy_prompt_id: str | None = None


class JobCreateResponse(BaseModel):
    job_id: str
    status: JobStatus


class WorkflowSyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    version: str
    workflow_ref: str | None = None
    sha256: str | None = None


class WorkflowSyncResponse(BaseModel):
    workflow_id: str
    version: str
    local_path: str
    cached: bool
    sha256: str | None = None


class WorkflowPackageRequest(BaseModel):
    """Package a ComfyUI API workflow into a reusable local bundle.

    Intended for internal/dev automation (OpenChamber/CI). No pricing fields.
    """

    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    version: str = "1.0.0"
    slug: str | None = None
    title: str | None = None
    description: str = ""
    category: str = "image"
    gpu: str = "24GB+"
    timeout_seconds: int = Field(default=900, ge=1)
    workflow: dict[str, Any]
    expose_params: list[str] | None = None
    custom_nodes: list[str] | None = None
    model_overrides: list[dict[str, Any]] = None
    update_index: bool = True


class WorkflowPackageResponse(BaseModel):
    workflow_id: str
    version: str
    slug: str
    bundle_dir: str
    index_path: str
    files: list[str]
    archive_path: str | None = None
    archive_sha256: str | None = None
    archive_size_bytes: int | None = None


class HealthResponse(BaseModel):
    status: str
    comfyui_ready: bool
    cache_writable: bool
    version: str


class CallbackPayload(BaseModel):
    """Payload posted to gpurun callback endpoint (canonical v1)."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    run_id: str
    status: str
    stage: str | None = None
    error: JobError | None = None
    output: dict[str, Any] | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    metrics: dict[str, Any] | None = None
    worker_job_id: str | None = None

    @field_validator("status")
    @classmethod
    def status_allowed(cls, value: str) -> str:
        allowed = {"running", "succeeded", "failed", "cancelled"}
        if value not in allowed:
            raise ValueError(f"callback status must be one of {sorted(allowed)}")
        return value
