"""Bootstrap bound workflow for serve mode (image templates).

When WORKFLOW_ID is set, download the workflow bundle and models via
apps/gpus external API, then install the workflow JSON into ComfyUI
user workflows so the UI can open it after start.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
from pathlib import Path

from worker.config import Settings, get_settings
from worker.models.fetcher import ModelFetcher, parse_model_file_spec
from worker.workflow.fetcher import WorkflowFetcher

logger = logging.getLogger(__name__)


def _comfy_workflows_dir(comfy_dir: str | None = None) -> Path:
    root = Path(comfy_dir or os.environ.get("COMFYUI_DIR", "/opt/ComfyUI"))
    target = root / "user" / "default" / "workflows"
    target.mkdir(parents=True, exist_ok=True)
    return target


async def bootstrap_bound_workflow(settings: Settings | None = None) -> Path | None:
    settings = settings or get_settings()
    workflow_id = (os.environ.get("WORKFLOW_ID") or "").strip()
    version = (os.environ.get("WORKFLOW_VERSION") or "1.0.0").strip()
    if not workflow_id:
        logger.info("bootstrap: WORKFLOW_ID not set; skip")
        return None
    if not settings.gpus_external_api_base:
        raise RuntimeError(
            "WORKFLOW_ID is set but GPUS_EXTERNAL_API_BASE is not configured"
        )

    wf = WorkflowFetcher(settings)
    mf = ModelFetcher(settings)
    try:
        logger.info("bootstrap: fetching workflow %s@%s", workflow_id, version)
        loaded, _cached = await wf.ensure_bundle(workflow_id, version)

        manifest = await wf.fetch_models_manifest(workflow_id, version)
        specs = [parse_model_file_spec(raw) for raw in manifest if isinstance(raw, dict)]
        if specs:
            await mf.fetch_all(specs)

        out_dir = _comfy_workflows_dir(settings.comfy_dir)
        safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in workflow_id)
        out_path = out_dir / (safe_name + ".json")
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(loaded.workflow, fh, ensure_ascii=False, indent=2)

        default_path = out_dir / "template_default.json"
        shutil.copyfile(out_path, default_path)
        logger.info("bootstrap: installed workflow at %s", out_path)
        return out_path
    finally:
        await wf.aclose()
        await mf.aclose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    asyncio.run(bootstrap_bound_workflow())


if __name__ == "__main__":
    main()
