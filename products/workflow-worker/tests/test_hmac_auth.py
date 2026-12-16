"""HMAC job token signing and verification."""

from __future__ import annotations

import time

import pytest
from pydantic import ValidationError

from worker.api.auth import sign_job_token, verify_job_token
from worker.api.schemas import JobCreate
from worker.util.errors import AuthError


SECRET = "hmac-test-secret"


def _job(**overrides):
    base = {
        "job_id": "job_1",
        "run_id": "run_1",
        "workflow_id": "wf_demo",
        "workflow_version": "1.0.0",
        "workflow_ref": "wf_demo@1.0.0",
        "params": {"prompt": "hi"},
        "output": {"scheme": "none"},
        "timeout_seconds": 60,
        "callback_url": "https://gpus.example.internal/api/internal/workflow-runs/run_1/callback",
        "token": "placeholder",
    }
    base.update(overrides)
    return base


def test_sign_and_verify_roundtrip():
    claims = {
        "job_id": "job_1",
        "run_id": "run_1",
        "workflow_id": "wf_demo",
        "workflow_version": "1.0.0",
        "exp": int(time.time()) + 3600,
    }
    token = sign_job_token(claims, SECRET)
    body = _job(token=token)
    job = JobCreate.model_validate(body)
    got = verify_job_token(token, SECRET, expected=job)
    assert got.job_id == "job_1"
    assert got.run_id == "run_1"


def test_rejects_tampered_signature():
    claims = {
        "job_id": "job_1",
        "run_id": "run_1",
        "workflow_id": "wf_demo",
        "workflow_version": "1.0.0",
    }
    token = sign_job_token(claims, SECRET)
    bad = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    with pytest.raises(AuthError, match="signature"):
        verify_job_token(bad, SECRET)


def test_rejects_expired_token():
    claims = {
        "job_id": "job_1",
        "run_id": "run_1",
        "workflow_id": "wf_demo",
        "workflow_version": "1.0.0",
        "exp": int(time.time()) - 10,
    }
    token = sign_job_token(claims, SECRET)
    with pytest.raises(AuthError, match="expired"):
        verify_job_token(token, SECRET)


def test_rejects_price_fields_in_job_create():
    with pytest.raises(ValidationError):
        JobCreate.model_validate(_job(amount=3, token="x"))


def test_rejects_price_fields_in_token_claims():
    with pytest.raises(ValueError, match="price/payment"):
        sign_job_token(
            {
                "job_id": "job_1",
                "run_id": "run_1",
                "workflow_id": "wf_demo",
                "workflow_version": "1.0.0",
                "amount": 9.9,
            },
            SECRET,
        )


def test_mismatch_job_id():
    claims = {
        "job_id": "job_other",
        "run_id": "run_1",
        "workflow_id": "wf_demo",
        "workflow_version": "1.0.0",
    }
    token = sign_job_token(claims, SECRET)
    job = JobCreate.model_validate(_job(token=token))
    with pytest.raises(AuthError, match="job_id"):
        verify_job_token(token, SECRET, expected=job)
