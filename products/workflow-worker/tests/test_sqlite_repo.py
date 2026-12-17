from __future__ import annotations

from datetime import datetime, timezone

import pytest

from worker.api.schemas import JobRecord, JobStatus
from worker.db.engine import get_session_factory, init_db
from worker.db.repo import JobRepository


@pytest.mark.asyncio
async def test_job_repo_roundtrip(tmp_path):
    db = f"sqlite+aiosqlite:///{tmp_path/'w.db'}"
    await init_db(db)
    repo = JobRepository(get_session_factory(db))
    rec = JobRecord(
        job_id="j1",
        run_id="r1",
        workflow_id="wf",
        workflow_version="1.0.0",
        status=JobStatus.queued,
        created_at=datetime.now(timezone.utc),
    )
    await repo.upsert(rec, payload={"k": "v"})
    row = await repo.get("j1")
    assert row is not None
    assert row.status == "queued"
    rec.status = JobStatus.succeeded
    await repo.upsert(rec)
    row2 = await repo.get("j1")
    assert row2.status == "succeeded"
