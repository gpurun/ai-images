"""Load workflow.json / models.json / resources.json from a bundle directory."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class LoadedBundle:
    root: Path
    workflow: dict[str, Any]
    models: list[dict[str, Any]] = field(default_factory=list)
    resources: dict[str, Any] = field(default_factory=dict)
    workflow_path: Path | None = None


def _read_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_bundle(root: str | Path) -> LoadedBundle:
    base = Path(root)
    workflow_path = None
    for name in ("workflow.json", "prompt.json", "graph.json"):
        candidate = base / name
        if candidate.is_file():
            workflow_path = candidate
            break
    if workflow_path is None:
        # Allow nested single directory
        subdirs = [p for p in base.iterdir() if p.is_dir()]
        if len(subdirs) == 1:
            return load_bundle(subdirs[0])
        raise FileNotFoundError(f"workflow.json not found under {base}")

    workflow = _read_json(workflow_path)
    models: list[dict[str, Any]] = []
    models_path = base / "models.json"
    if models_path.is_file():
        raw = _read_json(models_path)
        if isinstance(raw, list):
            models = raw
        elif isinstance(raw, dict) and "models" in raw:
            models = list(raw["models"])
    resources: dict[str, Any] = {}
    resources_path = base / "resources.json"
    if resources_path.is_file():
        resources = _read_json(resources_path)
        if not isinstance(resources, dict):
            resources = {"raw": resources}
    return LoadedBundle(
        root=base,
        workflow=workflow,
        models=models,
        resources=resources,
        workflow_path=workflow_path,
    )
