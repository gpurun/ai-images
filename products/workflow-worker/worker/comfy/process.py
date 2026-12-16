"""Ensure the local ComfyUI process is ready on :8188."""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import time
from typing import Any

import httpx

from worker.config import Settings

logger = logging.getLogger(__name__)


class ComfyProcess:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._proc: subprocess.Popen[Any] | None = None

    @property
    def base_url(self) -> str:
        return self.settings.comfyui_base_url

    async def wait_ready(self, timeout: float | None = None) -> bool:
        deadline = time.monotonic() + (
            timeout if timeout is not None else self.settings.comfy_ready_timeout_seconds
        )
        url = f"{self.base_url}/system_stats"
        async with httpx.AsyncClient(timeout=5.0) as client:
            while time.monotonic() < deadline:
                try:
                    resp = await client.get(url)
                    if resp.status_code == 200:
                        return True
                except Exception:  # noqa: BLE001
                    pass
                await asyncio.sleep(1.0)
        return False

    async def is_ready(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                resp = await client.get(f"{self.base_url}/system_stats")
                return resp.status_code == 200
        except Exception:  # noqa: BLE001
            return False

    def start_background(self) -> subprocess.Popen[Any]:
        if self._proc and self._proc.poll() is None:
            return self._proc
        comfy_dir = self.settings.comfy_dir
        env = os.environ.copy()
        cmd = [
            "python",
            "main.py",
            "--listen",
            "127.0.0.1",
            "--port",
            str(self.settings.comfyui_port),
        ]
        logger.info("starting ComfyUI: %s (cwd=%s)", " ".join(cmd), comfy_dir)
        self._proc = subprocess.Popen(
            cmd,
            cwd=comfy_dir,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return self._proc
