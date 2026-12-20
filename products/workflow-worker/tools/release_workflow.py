#!/usr/bin/env python3
"""One-command workflow bundle release.

Plan mode (default): analyze workflow and print confirmation items.
Apply mode (--yes): build bundle (and update index) so worker can reuse it.

No pricing/payment logic.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from worker.workflow.bundler import (  # noqa: E402
    build_bundle,
    collect_class_types,
    collect_model_names,
    infer_bindings,
    model_specs,
    _slugify,
)


def _load_json(path: str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _load_model_overrides(path: str | None) -> list[dict[str, Any]] | None:
    if not path:
        return None
    raw = _load_json(path)
    if isinstance(raw, dict) and isinstance(raw.get("models"), list):
        return raw["models"]
    if isinstance(raw, list):
        return raw
    raise SystemExit("--model-overrides must be a JSON list or {models:[...]}")


def _known_target(name: str) -> str | None:
    n = name.lower()
    if "vae" in n:
        return f"vae/{name}"
    if "clip" in n or "text_encoder" in n or "t5" in n or "qwen_2.5_vl" in n or "qwen3vl" in n:
        return f"text_encoders/{name}"
    if "lora" in n:
        return f"loras/{name}"
    if "controlnet" in n:
        return f"controlnet/{name}"
    if "upscale" in n or "ultrasharp" in n:
        return f"upscale_models/{name}"
    if "unet" in n or "diffusion" in n or "flux" in n or "qwen_image" in n or "minimax" in n:
        return f"diffusion_models/{name}"
    if name.endswith(('.ckpt',)):
        return f"checkpoints/{name}"
    return None


def analyze(workflow: dict[str, Any], *, workflow_id: str, version: str, output_root: str, slug: str | None, expose: list[str] | None, model_overrides: list[dict[str, Any]] | None, custom_nodes: list[str] | None) -> dict[str, Any]:
    slug = slug or _slugify(workflow_id)
    class_types = collect_class_types(workflow)
    model_names = collect_model_names(workflow)
    bindings = infer_bindings(workflow, expose=expose)
    overrides_by_name = {m.get("name"): m for m in (model_overrides or []) if isinstance(m, dict)}
    specs = model_specs(model_names, existing=model_overrides)

    confirmations: list[dict[str, str]] = []
    # version overwrite
    bundle_dir = Path(output_root) / slug / version
    if bundle_dir.exists():
        confirmations.append({
            "id": "overwrite_version",
            "severity": "warning",
            "message": f"目标版本已存在，将覆盖: {bundle_dir}",
        })

    # binding review
    prompt_keys = [k for k in bindings if "prompt" in k or "text" in k]
    if len(prompt_keys) > 1:
        confirmations.append({
            "id": "prompt_bindings",
            "severity": "review",
            "message": f"检测到多个文本/提示词参数绑定: {prompt_keys}，请确认哪些需要对外暴露（可用 --expose-param 指定）。",
        })
    exposed = list(bindings.keys())
    confirmations.append({
        "id": "exposed_params",
        "severity": "info",
        "message": f"将暴露参数 {len(exposed)} 个: {exposed}",
    })

    # model checks
    for spec in specs:
        name = spec.get("name")
        ov = overrides_by_name.get(name, {})
        target = spec.get("target") or ""
        suggested = _known_target(name or "")
        if target.startswith("models/") and suggested:
            confirmations.append({
                "id": f"model_target:{name}",
                "severity": "review",
                "message": f"模型 {name} 目标目录待确认，建议: {suggested}（当前自动值: {target}）。可用 --model-overrides 提供正确 target/sources/sha256。",
            })
        if not (spec.get("sources") or ov.get("sources")):
            confirmations.append({
                "id": f"model_source:{name}",
                "severity": "warning",
                "message": f"模型 {name} 缺少下载来源(sources)；生产复用前需补齐（sha256 也建议补齐）。",
            })
        if not (spec.get("sha256") or ov.get("sha256")):
            confirmations.append({
                "id": f"model_sha256:{name}",
                "severity": "info",
                "message": f"模型 {name} 未填写 sha256（建议生产前补齐）。",
            })

    # custom nodes
    if custom_nodes:
        confirmations.append({
            "id": "custom_nodes",
            "severity": "warning",
            "message": f"工作流声明了自定义节点 {custom_nodes}，请确认目标 worker 镜像已安装这些节点。",
        })
    else:
        # heuristic: non-core classes might be custom; but don't guess too hard
        pass

    # publish impact
    confirmations.append({
        "id": "publish_local",
        "severity": "info",
        "message": f"确认后将构建 bundle 并更新索引: {bundle_dir} (index: {Path(output_root)/'index.json'})。worker 配置 WORKFLOW_BUNDLE_LOCAL_DIR 指向该目录后即可按 workflow_id/version 复用。",
    })

    blocking = [c for c in confirmations if c["severity"] == "blocking"]
    needs_confirmation = any(c["severity"] in ("blocking", "review", "warning") for c in confirmations)
    return {
        "ok": True,
        "mode": "plan",
        "workflow_id": workflow_id,
        "version": version,
        "slug": slug,
        "bundle_dir": str(bundle_dir),
        "class_types": class_types,
        "model_names": model_names,
        "bindings": bindings,
        "exposed_params": exposed,
        "custom_nodes": custom_nodes or [],
        "confirmations": confirmations,
        "blocking_count": len(blocking),
        "needs_confirmation": needs_confirmation,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="One-command workflow bundle release (plan then --yes apply)")
    p.add_argument("--workflow-json", required=True, help="ComfyUI API workflow JSON")
    p.add_argument("--workflow-id", required=True)
    p.add_argument("--version", default="1.0.0")
    p.add_argument("--slug", default=None)
    p.add_argument("--output-root", default="./workflow-bundles")
    p.add_argument("--title", default=None)
    p.add_argument("--description", default="")
    p.add_argument("--category", default="image")
    p.add_argument("--gpu", default="24GB+")
    p.add_argument("--timeout-seconds", type=int, default=900)
    p.add_argument("--expose-param", action="append", default=None)
    p.add_argument("--custom-node", action="append", default=None)
    p.add_argument("--model-overrides", default=None, help="JSON list or {models:[...]} with target/sources/sha256")
    p.add_argument("--yes", action="store_true", help="confirm and perform build+publish (local index update)")
    p.add_argument("--apply-if-clear", action="store_true", help="auto-apply only when there are no confirmation items")
    p.add_argument("--json", action="store_true", help="print JSON report")
    args = p.parse_args()

    workflow = _load_json(args.workflow_json)
    overrides = _load_model_overrides(args.model_overrides)
    report = analyze(
        workflow,
        workflow_id=args.workflow_id,
        version=args.version,
        output_root=args.output_root,
        slug=args.slug,
        expose=args.expose_param,
        model_overrides=overrides,
        custom_nodes=args.custom_node,
    )

    should_apply = args.yes or (args.apply_if_clear and not report["needs_confirmation"])
    if not should_apply:
        report["mode"] = "plan"
        if args.apply_if_clear and report["needs_confirmation"]:
            report["blocked"] = "confirmation_required"
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"[PLAN] workflow={report['workflow_id']} version={report['version']} slug={report['slug']}")
            print(f"bundle_dir: {report['bundle_dir']}")
            print(f"models: {report['model_names']}")
            print(f"params: {report['exposed_params']}")
            print("confirmations:")
            for i, c in enumerate(report["confirmations"], 1):
                print(f"  {i}. [{c['severity']}] {c['message']}")
            if args.apply_if_clear and report["needs_confirmation"]:
                print("\nNo changes applied: confirmation required. Re-run with --yes after confirming.")
            else:
                print("\nRe-run with --yes to build and publish (update local bundle/index).")
        # non-zero to signal "needs confirmation/apply" in automation
        sys.exit(2 if report["needs_confirmation"] else 0)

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
        model_overrides=overrides,
        update_index=True,
    )
    out = {
        "ok": True,
        "mode": "applied",
        "workflow_id": result.workflow_id,
        "version": result.version,
        "slug": result.slug,
        "bundle_dir": str(result.bundle_dir),
        "index_path": str(result.index_path),
        "confirmations_acknowledged": len(report["confirmations"]),
    }
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"[APPLIED] bundle={out['bundle_dir']}")
        print(f"index={out['index_path']}")
        print("published: local bundle index updated (worker can reuse via WORKFLOW_BUNDLE_LOCAL_DIR)")


if __name__ == "__main__":
    main()
