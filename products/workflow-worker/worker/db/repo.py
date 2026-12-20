from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from worker.api.schemas import JobRecord
from worker.db.models import JobRow, utcnow


class JobRepository:
    def __init__(self, session_factory: async_sessionmaker) -> None:
        self._session_factory = session_factory

    async def upsert(self, record: JobRecord, payload: dict[str, Any] | None = None) -> None:
        async with self._session_factory() as session:
            row = await session.get(JobRow, record.job_id)
            if row is None:
                row = JobRow(
                    job_id=record.job_id,
                    run_id=record.run_id,
                    workflow_id=record.workflow_id,
                    workflow_version=record.workflow_version,
                    status=record.status.value,
                    created_at=record.created_at,
                    payload_json=payload,
                )
                session.add(row)
            row.run_id = record.run_id
            row.workflow_id = record.workflow_id
            row.workflow_version = record.workflow_version
            row.status = record.status.value
            row.stage = record.stage
            row.error = record.error.model_dump(mode="json") if record.error else None
            row.output = record.output
            row.comfy_prompt_id = record.comfy_prompt_id
            row.started_at = record.started_at
            row.finished_at = record.finished_at
            row.updated_at = utcnow()
            if payload is not None:
                row.payload_json = payload
            await session.commit()

    async def get(self, job_id: str) -> JobRow | None:
        async with self._session_factory() as session:
            return await session.get(JobRow, job_id)

    async def list_recent(self, limit: int = 50) -> list[JobRow]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(JobRow).order_by(JobRow.created_at.desc()).limit(limit)
            )
            return list(result.scalars().all())

    async def list_inflight(self) -> list[JobRow]:
        terminal = {"succeeded", "failed", "cancelled"}
        async with self._session_factory() as session:
            result = await session.execute(select(JobRow).where(JobRow.status.not_in(terminal)))
            return list(result.scalars().all())

    async def mark_failed(self, job_id: str, *, code: str, message: str, stage: str | None = None) -> JobRow | None:
        async with self._session_factory() as session:
            row = await session.get(JobRow, job_id)
            if row is None:
                return None
            if row.status in {"succeeded", "failed", "cancelled"}:
                return row
            prev = row.status
            row.status = "failed"
            row.stage = stage or row.stage or "startup_recovery"
            row.error = {"code": code, "message": message, "stage": row.stage, "details": {"previous_status": prev}}
            row.finished_at = utcnow()
            row.updated_at = utcnow()
            await session.commit()
            return row
