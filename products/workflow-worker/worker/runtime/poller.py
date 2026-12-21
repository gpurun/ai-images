"""Active job poller: claim -> execute -> heartbeat -> callback.

The worker is the only initiator: it repeatedly claims a queued run from
gpurun, executes it through JobRunner, and supervises it with heartbeats.
gpurun never contacts the worker.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from worker.api.auth import verify_job_token
from worker.api.schemas import JobCreate, JobRecord, JobStatus
from worker.config import Settings
from worker.gpurun.client import ClaimError, GpurunClient
from worker.pipeline.runner import JobRunner
from worker.util.errors import AuthError

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class WorkerPoller:
    def __init__(
        self,
        settings: Settings,
        runner: JobRunner,
        client: GpurunClient | None = None,
    ) -> None:
        self.settings = settings
        self.runner = runner
        self.client = client or GpurunClient(settings)
        self.jobs: dict[str, JobRecord] = {}
        self.active: dict[str, asyncio.Task[Any]] = {}
        self._poll_task: asyncio.Task[Any] | None = None
        self._stopping = asyncio.Event()
        self.last_claim_error: str | None = None

    def start(self) -> None:
        if self._poll_task is None or self._poll_task.done():
            self._stopping.clear()
            self._poll_task = asyncio.create_task(self._loop(), name="workflow-poller")

    async def stop(self) -> None:
        self._stopping.set()
        for task in list(self.active.values()):
            if not task.done():
                task.cancel()
        if self._poll_task is not None and not self._poll_task.done():
            self._poll_task.cancel()
        await asyncio.gather(
            *[t for t in list(self.active.values()) + ([self._poll_task] if self._poll_task else [])],
            return_exceptions=True,
        )
        await self.client.aclose()

    @property
    def running(self) -> bool:
        return self._poll_task is not None and not self._poll_task.done()

    async def _sleep(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self._stopping.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass

    async def _loop(self) -> None:
        logger.info(
            "workflow poller started worker_id=%s poll=%.1fs lease=%ss",
            self.settings.worker_id,
            self.settings.poll_interval_seconds,
            self.settings.lease_seconds,
        )
        while not self._stopping.is_set():
            try:
                if len(self.active) >= self.settings.max_concurrent_jobs:
                    await self._sleep(self.settings.poll_interval_seconds)
                    continue
                job = await self.client.claim()
                self.last_claim_error = None
                if job is None:
                    await self._sleep(self.settings.poll_interval_seconds)
                    continue
                self._accept(job)
            except (ClaimError, AuthError) as exc:
                self.last_claim_error = str(exc)
                logger.warning("claim failed err=%s", exc)
                await self._sleep(max(2.0, self.settings.poll_interval_seconds))
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                self.last_claim_error = str(exc)
                logger.exception("unexpected poller error")
                await self._sleep(max(2.0, self.settings.poll_interval_seconds))

    def _accept(self, job: JobCreate) -> None:
        try:
            verify_job_token(
                job.token,
                self.settings.job_token_hmac_secret,
                expected=job,
                expected_worker_id=self.settings.worker_id,
            )
        except AuthError as exc:
            logger.error("rejecting claimed job run_id=%s err=%s", job.run_id, exc)
            return
        if job.job_id in self.jobs or job.job_id in self.active:
            logger.warning("duplicate claimed job ignored job_id=%s", job.job_id)
            return

        record = JobRecord(
            job_id=job.job_id,
            run_id=job.run_id,
            workflow_id=job.workflow_id,
            workflow_version=job.workflow_version,
            status=JobStatus.queued,
            created_at=_utcnow(),
        )
        self.jobs[job.job_id] = record
        task = asyncio.create_task(self._run_job(job, record), name=f"job-{job.job_id}")
        self.active[job.job_id] = task
        task.add_done_callback(lambda _t: self.active.pop(job.job_id, None))
        logger.info("claimed job run_id=%s workflow=%s@%s", job.run_id, job.workflow_id, job.workflow_version)

    async def _run_job(self, job: JobCreate, record: JobRecord) -> None:
        heartbeat = asyncio.create_task(
            self._heartbeat_loop(job, record), name=f"heartbeat-{job.job_id}"
        )
        try:
            await self.runner.run(job, record)
        except asyncio.CancelledError:
            # runner already sends a cancelled callback via its own handler
            raise
        except Exception:  # noqa: BLE001
            logger.exception("job task crashed run_id=%s", job.run_id)
        finally:
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)

    async def _heartbeat_loop(self, job: JobCreate, record: JobRecord) -> None:
        interval = self.settings.heartbeat_interval_seconds
        while not self._stopping.is_set():
            await self._sleep(interval)
            if self._stopping.is_set():
                return
            try:
                res = await self.client.heartbeat(
                    job,
                    stage=record.stage,
                    metrics={"comfy_prompt_id": record.comfy_prompt_id} if record.comfy_prompt_id else None,
                )
            except (ClaimError, AuthError) as exc:
                logger.warning("heartbeat failed run_id=%s err=%s", job.run_id, exc)
                continue
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                logger.exception("heartbeat error run_id=%s", job.run_id)
                continue
            if res.get("desired_state") == "cancelled":
                logger.info("gpurun requested cancellation run_id=%s", job.run_id)
                task = self.active.get(job.job_id)
                if task and not task.done():
                    task.cancel()
                return
