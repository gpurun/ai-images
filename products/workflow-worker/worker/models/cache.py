"""Model cache with per-key locking and atomic rename."""

from __future__ import annotations

import asyncio
import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from worker.util.hash import sha256_file


class ModelCache:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._locks: dict[str, asyncio.Lock] = {}
        self._meta_lock = asyncio.Lock()

    def path_for_sha256(self, digest: str) -> Path:
        return self.root / "by-sha256" / digest[:2] / digest

    def path_for_key(self, key: str) -> Path:
        safe = key.replace("/", "__").replace(":", "_")
        return self.root / "by-key" / safe

    async def _lock_for(self, key: str) -> asyncio.Lock:
        async with self._meta_lock:
            lock = self._locks.get(key)
            if lock is None:
                lock = asyncio.Lock()
                self._locks[key] = lock
            return lock

    @asynccontextmanager
    async def exclusive(self, key: str) -> AsyncIterator[None]:
        lock = await self._lock_for(key)
        async with lock:
            yield

    def has_valid(self, path: Path, expected_sha256: str | None = None) -> bool:
        if not path.is_file():
            return False
        if expected_sha256 and sha256_file(path) != expected_sha256:
            return False
        return True

    def atomic_install(self, src_tmp: Path, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src_tmp, dest)
        return dest

    def make_temp(self, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".part", dir=dest.parent)
        os.close(fd)
        return Path(name)
