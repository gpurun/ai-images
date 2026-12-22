"""Bootstrap bound workflow for serve mode (image templates).

When WORKFLOW_ID is set, download/load the workflow bundle and models, then install
workflow JSON into ComfyUI user workflows so the UI can open it after start.

Supports both external API mode (GPURUN_BASE_URL) and local bundle mode
(WORKFLOW_BUNDLE_LOCAL_DIR).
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


def _parse_workflow_ids() -> list[tuple[str, str]]:
    raw = (os.environ.get("WORKFLOW_IDS") or os.environ.get("WORKFLOW_ID") or "").strip()
    version_default = (os.environ.get("WORKFLOW_VERSION") or "1.0.0").strip() or "1.0.0"
    items: list[tuple[str, str]] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "@" in part:
            wf_id, ver = part.split("@", 1)
            wf_id, ver = wf_id.strip(), (ver.strip() or version_default)
        else:
            wf_id, ver = part, version_default
        if wf_id:
            items.append((wf_id, ver))
    # de-dupe while preserving order
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


async def bootstrap_bound_workflow(settings: Settings | None = None) -> Path | None:
    settings = settings or get_settings()
    workflow_items = _parse_workflow_ids()
    if not workflow_items:
        logger.info("bootstrap: WORKFLOW_ID/WORKFLOW_IDS not set; skip")
        return None
    if not settings.gpus_external_api_base and not settings.workflow_bundle_local_dir:
        raise RuntimeError(
            "WORKFLOW_ID is set but neither GPURUN_BASE_URL nor WORKFLOW_BUNDLE_LOCAL_DIR is configured"
        )

    wf = WorkflowFetcher(settings)
    mf = ModelFetcher(settings)
    out_path: Path | None = None
    try:
        out_dir = _comfy_workflows_dir(settings.comfy_dir)
        for idx, (workflow_id, version) in enumerate(workflow_items):
            logger.info("bootstrap: loading workflow %s@%s", workflow_id, version)
            loaded, cached = await wf.ensure_bundle(workflow_id, version)

            manifest = await wf.fetch_models_manifest(workflow_id, version)
            if not manifest and loaded.models:
                manifest = loaded.models
            specs = [parse_model_file_spec(raw) for raw in manifest if isinstance(raw, dict)]
            if specs:
                logger.info("bootstrap: ensuring %s model(s) cached=%s", len(specs), cached)
                await mf.fetch_all(specs)

            safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in workflow_id)
            out_path = out_dir / (safe_name + ".json")
            with open(out_path, "w", encoding="utf-8") as fh:
                json.dump(loaded.workflow, fh, ensure_ascii=False, indent=2)
            logger.info("bootstrap: installed workflow at %s", out_path)

            if idx == 0:
                default_path = out_dir / "template_default.json"
                shutil.copyfile(out_path, default_path)
                logger.info("bootstrap: set default workflow %s", workflow_id)
        return out_path
    finally:
        await wf.aclose()
        await mf.aclose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    asyncio.run(bootstrap_bound_workflow())


if __name__ == "__main__":
    main()
