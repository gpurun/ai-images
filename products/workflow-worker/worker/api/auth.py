"""HMAC job-token verification.

Token format (compact):
  base64url(json_claims) + "." + base64url(hmac_sha256(secret, body))

Claims must not include price/payment fields (enforced by JobTokenClaims).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from worker.api.schemas import FORBIDDEN_JOB_FIELDS, JobCreate, JobTokenClaims
from worker.util.errors import AuthError


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def sign_job_token(claims: dict[str, Any], secret: str) -> str:
    """Create an HMAC job token. Used by tests and by apps/gpus (mirror)."""
    hit = sorted(FORBIDDEN_JOB_FIELDS.intersection(claims.keys()))
    if hit:
        raise ValueError(f"job token must not include price/payment fields: {', '.join(hit)}")
    body = _b64url_encode(
        json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    sig = _b64url_encode(
        hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    return f"{body}.{sig}"


def verify_job_token(
    token: str,
    secret: str,
    *,
    expected: JobCreate | None = None,
    expected_worker_id: str = "",
    now: int | None = None,
) -> JobTokenClaims:
    if not secret:
        raise AuthError("WORKFLOW_JOB_HMAC_SECRET is not configured")
    if not token or "." not in token:
        raise AuthError("malformed job token")

    body, _, signature = token.partition(".")
    if not body or not signature:
        raise AuthError("malformed job token")

    expected_sig = _b64url_encode(
        hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(expected_sig, signature):
        raise AuthError("invalid job token signature")

    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise AuthError("invalid job token payload") from exc

    if not isinstance(payload, dict):
        raise AuthError("invalid job token payload")

    try:
        claims = JobTokenClaims.model_validate(payload)
    except Exception as exc:  # pydantic ValidationError
        raise AuthError(str(exc)) from exc

    clock = now if now is not None else int(time.time())
    if claims.exp is not None and clock > claims.exp:
        raise AuthError("job token expired")

    if expected is not None:
        if claims.job_id != expected.job_id:
            raise AuthError("job_id mismatch with token")
        if claims.run_id != expected.run_id:
            raise AuthError("run_id mismatch with token")
        if claims.workflow_id != expected.workflow_id:
            raise AuthError("workflow_id mismatch with token")
        if claims.workflow_version != expected.workflow_version:
            raise AuthError("workflow_version mismatch with token")

    if expected_worker_id and claims.worker_id != expected_worker_id:
        raise AuthError("worker_id mismatch with token")

    return claims
