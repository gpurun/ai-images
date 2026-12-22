"""Build a reusable workflow bundle directory.

This is the "develop once -> package -> reuse" automation path.
It intentionally contains no pricing/payment logic.
"""

from __future__ import annotations

import hashlib
import json
import re
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MODEL_KEYS = ("unet_name", "clip_name", "vae_name", "lora_name", "ckpt_name", "model_name", "upscale_model", "audio_model")
MODEL_EXTS = (".safetensors", ".pth", ".pt", ".onnx", ".ckpt", ".bin", ".gguf")

DEFAULT_INPUT_HINTS = {
    "text": {"type": "string", "name_hint": "prompt"},
    "prompt": {"type": "string", "name_hint": "prompt"},
    "seed": {"type": "integer", "name_hint": "seed"},
    "noise_seed": {"type": "integer", "name_hint": "seed"},
    "steps": {"type": "integer", "name_hint": "steps"},
    "cfg": {"type": "number", "name_hint": "cfg"},
    "width": {"type": "integer", "name_hint": "width"},
    "height": {"type": "integer", "name_hint": "height"},
    "batch_size": {"type": "integer", "name_hint": "batch_size"},
    "denoise": {"type": "number", "name_hint": "denoise"},
    "sampler_name": {"type": "string", "name_hint": "sampler"},
    "scheduler": {"type": "string", "name_hint": "scheduler"},
    "filename_prefix": {"type": "string", "name_hint": "filename_prefix"},
    "image": {"type": "string", "name_hint": "image"},
    "video": {"type": "string", "name_hint": "video"},
    "audio": {"type": "string", "name_hint": "audio"},
}


class BundleBuildError(ValueError):
    pass


def _slugify(value: str) -> str:
    v = value.strip().lower()
    v = re.sub(r"[^a-z0-9._-]+", "-", v)
    v = re.sub(r"-+", "-", v).strip("-")
    return v or "workflow"


def _ensure_api_workflow(workflow: Any) -> dict[str, Any]:
    if not isinstance(workflow, dict) or not workflow:
        raise BundleBuildError("workflow must be a non-empty ComfyUI API workflow object")
    # API format: node_id -> {class_type, inputs}
    if "nodes" in workflow and "links" in workflow:
        raise BundleBuildError(
            "workflow looks like ComfyUI UI format; export/save API format (prompt graph) before bundling"
        )
    for node_id, node in workflow.items():
        if not isinstance(node, dict) or "class_type" not in node:
            raise BundleBuildError(f"node {node_id} is not API-format node (missing class_type)")
        if not isinstance(node.get("inputs", {}), dict):
            raise BundleBuildError(f"node {node_id}.inputs must be an object")
    return workflow


def collect_class_types(workflow: dict[str, Any]) -> list[str]:
    out = sorted({str(n.get("class_type")) for n in workflow.values() if isinstance(n, dict) and n.get("class_type")})
    return out


def collect_model_names(workflow: dict[str, Any]) -> list[str]:
    found: set[str] = set()
    for node in workflow.values():
        inputs = node.get("inputs", {}) if isinstance(node, dict) else {}
        if not isinstance(inputs, dict):
            continue
        for key, value in inputs.items():
            if not isinstance(value, str):
                continue
            if key in MODEL_KEYS or value.lower().endswith(MODEL_EXTS):
                if "/" not in value and "\\" not in value and "." in value:
                    found.add(value)
    return sorted(found)


def infer_bindings(workflow: dict[str, Any], expose: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """Heuristic param bindings from common node inputs.

    expose: optional allowlist of param names to keep.
    """
    bindings: dict[str, dict[str, Any]] = {}
    # stable scan order by node id numeric then string
    def node_key(k: str) -> tuple[int, str]:
        return (int(k), k) if k.isdigit() else (10**9, k)

    for node_id in sorted(workflow.keys(), key=node_key):
        node = workflow[node_id]
        inputs = node.get("inputs", {}) if isinstance(node, dict) else {}
        if not isinstance(inputs, dict):
            continue
        class_type = str(node.get("class_type") or "")
        for input_name, value in inputs.items():
            if isinstance(value, list):
                continue  # connection
            if input_name not in DEFAULT_INPUT_HINTS:
                continue
            hint = DEFAULT_INPUT_HINTS[input_name]
            name = hint["name_hint"]
            # disambiguate common duplicates
            if name in bindings:
                if name == "prompt":
                    # prefer positive prompt-like node names
                    lower_ct = class_type.lower()
                    if "negative" in str(inputs.get("text", "")).lower() or "negative" in lower_ct:
                        name = "negative_prompt"
                    else:
                        name = f"prompt_{node_id}"
                else:
                    name = f"{name}_{node_id}"
            bindings[name] = {"node_id": str(node_id), "input": input_name}
    # keep first prompt as "prompt" when obvious
    if "prompt" not in bindings:
        for k in list(bindings):
            if k.startswith("prompt_"):
                bindings["prompt"] = bindings.pop(k)
                break
    if expose:
        bindings = {k: v for k, v in bindings.items() if k in expose}
    return bindings


def build_schema(workflow: dict[str, Any], bindings: dict[str, dict[str, Any]], *, workflow_id: str, version: str, title: str | None = None, description: str = "") -> dict[str, Any]:
    inputs = []
    for name, target in bindings.items():
        node = workflow.get(str(target["node_id"]), {})
        default = (node.get("inputs") or {}).get(target["input"])
        itype = "string"
        if isinstance(default, bool):
            itype = "boolean"
        elif isinstance(default, int):
            itype = "integer"
        elif isinstance(default, float):
            itype = "number"
        inputs.append({
            "name": name,
            "type": itype,
            "default": default,
            "description": f"Maps to node {target['node_id']}.{target['input']}",
            "target": {"node_id": target["node_id"], "input": target["input"]},
        })
    return {
        "workflow_id": workflow_id,
        "version": version,
        "title": title or workflow_id,
        "description": description or "Packaged workflow bundle.",
        "inputs": inputs,
        "outputs": [{"name": "files", "type": "array<string>", "description": "ComfyUI output files."}],
    }



def _normalize_custom_node(entry: Any) -> dict[str, Any]:
    if isinstance(entry, str):
        name = entry.strip()
        item: dict[str, Any] = {"name": name, "required": True}
        low = name.lower()
        if low.startswith("todo"):
            item["status"] = "unconfirmed"
        if "verify" in low or "built-in" in low:
            item["status"] = "verify"
        return item
    if isinstance(entry, dict):
        item = dict(entry)
        item.setdefault("name", str(item.get("name") or item.get("package") or "unknown"))
        item.setdefault("required", True)
        return item
    return {"name": str(entry), "required": True}


def build_custom_nodes_manifest(*, workflow_id: str, version: str, custom_nodes: list[Any] | None = None) -> dict[str, Any]:
    nodes = [_normalize_custom_node(x) for x in (custom_nodes or []) if str(x).strip()]
    return {
        "schema_version": 1,
        "workflow_id": workflow_id,
        "version": version,
        "custom_nodes": nodes,
    }

def model_specs(model_names: list[str], existing: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    by_name = {m.get("name"): m for m in (existing or []) if isinstance(m, dict) and m.get("name")}
    out = []
    for name in model_names:
        if name in by_name:
            out.append(by_name[name])
            continue
        out.append({
            "name": name,
            "sha256": None,
            "target": f"models/{name}",
            "sources": {},
            "notes": "TODO: map target dir (diffusion_models/text_encoders/vae/...) and fill sources+sha256 before production.",
        })
    return out


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


@dataclass
class BuildResult:
    bundle_dir: Path
    index_path: Path
    workflow_id: str
    version: str
    slug: str
    archive_path: Path | None = None
    archive_sha256: str | None = None
    archive_size_bytes: int | None = None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _build_archive(bundle_dir: Path) -> tuple[Path, str, int]:
    archive = bundle_dir.parent / f"{bundle_dir.name}.tar.zst"
    # Prefer zstd tar; fallback to plain tar.gz if zstd unavailable.
    try:
        import zstandard  # type: ignore

        tmp = archive.with_suffix(".tar")
        with tarfile.open(tmp, "w") as tf:
            for p in sorted(bundle_dir.rglob("*")):
                if p.is_file():
                    tf.add(p, arcname=str(p.relative_to(bundle_dir.parent)))
        cctx = zstandard.ZstdCompressor(level=10)
        with tmp.open("rb") as src, archive.open("wb") as dst:
            cctx.copy_stream(src, dst)
        tmp.unlink(missing_ok=True)
    except Exception:
        archive = bundle_dir.parent / f"{bundle_dir.name}.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            for p in sorted(bundle_dir.rglob("*")):
                if p.is_file():
                    tf.add(p, arcname=str(p.relative_to(bundle_dir.parent)))
    return archive, _sha256_file(archive), archive.stat().st_size


def build_bundle(
    *,
    output_root: str | Path,
    workflow: dict[str, Any],
    workflow_id: str,
    version: str = "1.0.0",
    slug: str | None = None,
    title: str | None = None,
    description: str = "",
    category: str = "image",
    gpu: str = "24GB+",
    timeout_seconds: int = 900,
    expose_params: list[str] | None = None,
    custom_nodes: list[str] | None = None,
    model_overrides: list[dict[str, Any]] | None = None,
    extra_resources: dict[str, Any] | None = None,
    update_index: bool = True,
    build_archive: bool = True,
) -> BuildResult:
    workflow = _ensure_api_workflow(workflow)
    slug = slug or _slugify(workflow_id)
    out = Path(output_root)
    bdir = out / slug / version
    bdir.mkdir(parents=True, exist_ok=True)

    class_types = collect_class_types(workflow)
    model_names = collect_model_names(workflow)
    bindings = infer_bindings(workflow, expose=expose_params)
    schema = build_schema(workflow, bindings, workflow_id=workflow_id, version=version, title=title, description=description)

    models = model_specs(model_names, existing=model_overrides)
    resources = {
        "workflow_id": workflow_id,
        "version": version,
        "category": category,
        "gpu": gpu,
        "timeout_seconds": timeout_seconds,
        "custom_nodes": custom_nodes or [],
        "class_types": class_types,
        "notes": "Auto-packaged workflow bundle. Verify model sources/sha256 and node compatibility before production.",
        **(extra_resources or {}),
    }
    bundle_meta = {
        "workflow_id": workflow_id,
        "version": version,
        "slug": slug,
        "title": title or workflow_id,
        "workflow_file": "workflow.json",
        "models_file": "models.json",
        "resources_file": "resources.json",
        "schema_file": "schema.json",
        "params_file": "params.json",
        "custom_nodes_file": "custom_nodes.json",
        "readme_file": "README.md",
    }
    params = {
        "schema_version": 1,
        "workflow_id": workflow_id,
        "version": version,
        "bindings": bindings,
    }
    readme = f"""# {workflow_id}

- Version: `{version}`
- Category: `{category}`
- Models: {len(models)}
- Custom nodes: {len(custom_nodes or [])}

Generated bundle for workflow-worker dynamic loading.
Check `params.json` bindings and `models.json` sources/sha256 before production reuse.
"""

    _write_json(bdir / "workflow.json", workflow)
    _write_json(bdir / "models.json", {"models": models})
    _write_json(bdir / "resources.json", resources)
    _write_json(bdir / "schema.json", schema)
    _write_json(bdir / "params.json", params)
    _write_json(bdir / "custom_nodes.json", build_custom_nodes_manifest(workflow_id=workflow_id, version=version, custom_nodes=custom_nodes))
    (bdir / "README.md").write_text(readme, encoding="utf-8")

    archive_path = archive_sha256 = None
    archive_size_bytes = None
    if build_archive:
        archive_path, archive_sha256, archive_size_bytes = _build_archive(bdir)
        bundle_meta["archive_file"] = archive_path.name
        bundle_meta["archive_sha256"] = archive_sha256
        bundle_meta["archive_size_bytes"] = archive_size_bytes
    _write_json(bdir / "bundle.json", bundle_meta)

    index_path = out / "index.json"
    index: dict[str, Any] = {"bundles": []}
    if index_path.is_file():
        try:
            raw = json.loads(index_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("bundles"), list):
                index = raw
        except (OSError, ValueError, json.JSONDecodeError):
            index = {"bundles": []}
    bundles = [b for b in index.get("bundles", []) if not (b.get("workflow_id") == workflow_id and str(b.get("version")) == version)]
    entry: dict[str, Any] = {
        "workflow_id": workflow_id,
        "version": version,
        "category": category,
        "classification": "A" if not (custom_nodes or []) else "B",
        "model_count": len(models),
        "custom_nodes": custom_nodes or [],
        "slug": slug,
        "path": f"{slug}/{version}",
    }
    if archive_path:
        entry["archive_file"] = archive_path.name
        entry["archive_sha256"] = archive_sha256
        entry["archive_size_bytes"] = archive_size_bytes
    bundles.append(entry)
    index["bundles"] = sorted(bundles, key=lambda x: (str(x.get("slug")), str(x.get("version"))))
    if update_index:
        _write_json(index_path, index)

    return BuildResult(bundle_dir=bdir, index_path=index_path, workflow_id=workflow_id, version=version, slug=slug, archive_path=archive_path, archive_sha256=archive_sha256, archive_size_bytes=archive_size_bytes)
