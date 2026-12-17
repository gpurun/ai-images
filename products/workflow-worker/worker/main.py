"""Process entry: run the internal FastAPI server on Uvicorn."""

from __future__ import annotations

import logging
import sys

import uvicorn

from worker.api.app import create_app
from worker.config import get_settings


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    settings = get_settings()
    settings.ensure_local_dirs()
    app = create_app(settings)
    uvicorn.run(
        app,
        host=settings.worker_api_host,
        port=settings.worker_api_port,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
