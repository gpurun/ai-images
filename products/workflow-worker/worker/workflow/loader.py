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
    param_bindings: dict[str, Any] = field(default_factory=dict)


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

    param_bindings: dict[str, Any] = {}
    params_path = base / "params.json"
    if params_path.is_file():
        raw_params = _read_json(params_path)
        if isinstance(raw_params, dict):
            candidate = raw_params.get("bindings")
            if isinstance(candidate, dict):
                param_bindings = candidate
            else:
                param_bindings = {
                    k: v for k, v in raw_params.items() if k not in {"schema_version", "workflow_id", "version"}
                }
    legacy_bindings = workflow.pop("_worker_param_bindings", None)
    if isinstance(legacy_bindings, dict):
        param_bindings = {**legacy_bindings, **param_bindings}

    return LoadedBundle(
        root=base,
        workflow=workflow,
        models=models,
        resources=resources,
        workflow_path=workflow_path,
        param_bindings=param_bindings,
    )
