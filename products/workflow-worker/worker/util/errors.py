"""Stage-aware errors for the execution pipeline."""

from __future__ import annotations

from typing import Any


class WorkerError(Exception):
    def __init__(self, message: str, *, code: str = "WORKER_ERROR") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class AuthError(WorkerError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="AUTH_INVALID")


class StageError(WorkerError):
    """Failure tied to a pipeline stage."""

    def __init__(
        self,
        stage: str,
        message: str,
        *,
        code: str | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message, code=code or f"{stage.upper()}_FAILED")
        self.stage = stage
        self.details = details


class WorkflowFetchError(StageError):
    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__("workflow_fetch", message, details=details)


class ModelFetchError(StageError):
    def __init__(
        self,
        message: str,
        *,
        name: str | None = None,
        errors: list[tuple[str, str]] | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(
            "model_fetch",
            message,
            details=details
            or {
                "name": name,
                "errors": [{"source": s, "error": e} for s, e in (errors or [])],
            },
        )
        self.name = name
        self.source_errors = errors or []


class ExecuteError(StageError):
    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__("execute", message, details=details)


class UploadError(StageError):
    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__("upload", message, details=details)
