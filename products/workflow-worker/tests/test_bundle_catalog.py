from __future__ import annotations

import json
from pathlib import Path

from worker.pipeline.runner import JobRunner
from worker.workflow.loader import load_bundle


def test_converted_wd261202_bundles_load():
    root = Path(__file__).resolve().parents[1] / "workflow-bundles"
    index = json.loads((root / "index.json").read_text(encoding="utf-8"))
    bundles = index["bundles"]
    assert len(bundles) == 16

    by_id = {b["workflow_id"]: b for b in bundles}
    assert by_id["V7WF_15_出图_QwenImage"]["classification"] == "A"
    assert by_id["WD261202_贴脸验证工作流"]["classification"] == "A"

    for item in bundles:
        bdir = root / item["path"]
        loaded = load_bundle(bdir)
        assert isinstance(loaded.workflow, dict)
        assert (bdir / "models.json").is_file()
        assert (bdir / "resources.json").is_file()
        assert (bdir / "schema.json").is_file()
        assert (bdir / "custom_nodes.txt").is_file()
        assert (bdir / "README.md").is_file()

    # A-class smoke: QwenImage has 3 known model sources
    a = root / by_id["V7WF_15_出图_QwenImage"]["path"] / "models.json"
    models = json.loads(a.read_text(encoding="utf-8"))["models"]
    assert len(models) == 3
    assert all(m["sources"] for m in models)
    assert all(m["target"].startswith(("diffusion_models/", "text_encoders/", "vae/")) for m in models)


def test_bundle_dirs_are_ascii_and_params_bindings_apply():
    root = Path(__file__).resolve().parents[1] / "workflow-bundles"
    index = json.loads((root / "index.json").read_text(encoding="utf-8"))

    for item in index["bundles"]:
        slug = str(item["slug"])
        assert slug.isascii()
        bdir = root / item["path"]
        assert bdir.parent.name == slug

        params_doc = json.loads((bdir / "params.json").read_text(encoding="utf-8"))
        bindings = params_doc["bindings"]
        assert bindings

        loaded = load_bundle(bdir)
        assert loaded.param_bindings == bindings

        key, target = next(iter(bindings.items()))
        if isinstance(target, dict) and isinstance(target.get("targets"), list):
            target = target["targets"][0]
        node_id = str(target["node_id"])
        input_name = str(target["input"])
        applied = JobRunner._apply_params(
            object(), loaded.workflow, {key: "test-value"}, bindings
        )
        assert applied[node_id]["inputs"][input_name] == "test-value"


def test_product_bundles_index_and_readme_exist():
    root = Path(__file__).resolve().parents[2] / "bundles"
    repo_root = Path(__file__).resolve().parents[3]
    index = json.loads((root / "index.json").read_text(encoding="utf-8"))
    assert (root / "INDEX.md").is_file()
    assert len(index["bundles"]) == 31

    workflow_bundles = [b for b in index["bundles"] if b.get("kind", "workflow") == "workflow"]
    service_bundles = [b for b in index["bundles"] if b.get("kind") == "service"]
    assert len(workflow_bundles) == 16
    assert len(service_bundles) == 15

    for item in index["bundles"]:
        slug = str(item["slug"])
        assert slug.isascii()
        bdir = root / item["path"]
        assert bdir.is_dir()
        assert bdir.name == slug
        assert (bdir / "README.md").is_file()
        assert (bdir / "run.sh").is_file()
        assert (bdir / "params.json").is_file()

    for item in service_bundles:
        bdir = root / item["path"]
        assert (bdir / "bundle.json").is_file()
        assert (bdir / "manifest.json").is_file()
        assert (bdir / "docker-compose.yaml").is_file()
        assert (bdir / ".env.example").is_file()
        assert (bdir / "models.json").is_file()
        assert (bdir / "schema.json").is_file()
        assert (repo_root / item["source_product"]).is_dir()
        bundle = json.loads((bdir / "bundle.json").read_text(encoding="utf-8"))
        assert bundle["kind"] == "service"
        assert bundle["runtime_image"] == item["runtime_image"]
