#!/usr/bin/env python3
"""Package a ComfyUI API workflow JSON into a reusable workflow-worker bundle.

Example:
  python tools/package_bundle.py \
    --workflow-json ./myflow.api.json \
    --workflow-id my-flow --version 1.0.0 \
    --output-root ./workflow-bundles \
    --title "My Flow" --category image
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from worker.workflow.bundler import build_bundle  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--workflow-json", required=True, help="ComfyUI API-format workflow JSON")
    p.add_argument("--workflow-id", required=True)
    p.add_argument("--version", default="1.0.0")
    p.add_argument("--slug", default=None)
    p.add_argument("--output-root", default="./workflow-bundles")
    p.add_argument("--title", default=None)
    p.add_argument("--description", default="")
    p.add_argument("--category", default="image")
    p.add_argument("--gpu", default="24GB+")
    p.add_argument("--timeout-seconds", type=int, default=900)
    p.add_argument("--expose-param", action="append", default=None, help="repeatable allowlist of param names")
    p.add_argument("--custom-node", action="append", default=None, help="repeatable custom node package name")
    p.add_argument("--model-overrides", default=None, help="JSON file: [{name,target,sources,sha256,...}] ")
    p.add_argument("--no-update-index", action="store_true")
    args = p.parse_args()

    workflow = json.loads(Path(args.workflow_json).read_text(encoding="utf-8"))
    model_overrides = None
    if args.model_overrides:
        model_overrides = json.loads(Path(args.model_overrides).read_text(encoding="utf-8"))
        if isinstance(model_overrides, dict) and isinstance(model_overrides.get("models"), list):
            model_overrides = model_overrides["models"]

    result = build_bundle(
        output_root=args.output_root,
        workflow=workflow,
        workflow_id=args.workflow_id,
        version=args.version,
        slug=args.slug,
        title=args.title,
        description=args.description,
        category=args.category,
        gpu=args.gpu,
        timeout_seconds=args.timeout_seconds,
        expose_params=args.expose_param,
        custom_nodes=args.custom_node,
        model_overrides=model_overrides,
        update_index=not args.no_update_index,
        build_archive=True,
    )
    print(json.dumps({
        "ok": True,
        "workflow_id": result.workflow_id,
        "version": result.version,
        "slug": result.slug,
        "bundle_dir": str(result.bundle_dir),
        "index_path": str(result.index_path),
        "archive_path": str(result.archive_path) if result.archive_path else None,
        "archive_sha256": result.archive_sha256,
        "archive_size_bytes": result.archive_size_bytes,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
