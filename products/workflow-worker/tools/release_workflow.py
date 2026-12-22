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
                "severity": "blocking",
                "message": f"模型 {name} 缺少下载来源(sources)；发布/生产前必须补齐。",
            })
        if not (spec.get("sha256") or ov.get("sha256")):
            confirmations.append({
                "id": f"model_sha256:{name}",
                "severity": "blocking",
                "message": f"模型 {name} 缺少 sha256；发布/生产前必须补齐。",
            })
        if not (spec.get("size_bytes") or ov.get("size_bytes")):
            confirmations.append({
                "id": f"model_size:{name}",
                "severity": "blocking",
                "message": f"模型 {name} 缺少 size_bytes；发布/生产前必须补齐。",
            })

    # custom nodes
    custom_node_items = []
    for raw in (custom_nodes or []):
        s = str(raw).strip()
        if not s:
            continue
        low = s.lower()
        status = "declared"
        if low.startswith("todo") or "unconfirmed" in low:
            status = "unconfirmed"
        elif "verify" in low or "待验证" in s:
            status = "verify"
        custom_node_items.append({"name": s, "status": status})
    if custom_node_items:
        bad = [c["name"] for c in custom_node_items if c["status"] in ("unconfirmed", "verify")]
        if bad:
            confirmations.append({
                "id": "custom_nodes_unconfirmed",
                "severity": "blocking",
                "message": f"custom_nodes 含未确认项（TODO/unconfirmed/verify），发布前必须确认来源+ref: {bad}",
            })
        else:
            confirmations.append({
                "id": "custom_nodes",
                "severity": "review",
                "message": f"工作流声明了自定义节点 {custom_nodes}，请确认目标 worker 镜像已安装这些节点。",
            })
    else:
        confirmations.append({
            "id": "custom_nodes_unconfirmed",
            "severity": "review",
            "message": f"未声明 custom_nodes。检测到 class_types={class_types}；请确认全部为 ComfyUI 内置节点，否则传 --custom-node。",
        })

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
        "custom_node_items": custom_node_items,
        "confirmations": confirmations,
        "blocking_count": len(blocking),
        "needs_confirmation": needs_confirmation,
    }


def _http_json(method: str, url: str, token: str, payload: dict[str, Any] | None = None, timeout: int = 60) -> dict[str, Any]:
    import urllib.request
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"authorization": f"Bearer {token}"}
    if data is not None:
        headers["content-type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        body = resp.read().decode("utf-8", errors="replace")
    return json.loads(body) if body else {}


def _http_put_bytes(url: str, data: bytes, content_type: str = "application/octet-stream", timeout: int = 300) -> dict[str, Any]:
    import urllib.request
    req = urllib.request.Request(url, data=data, headers={"content-type": content_type}, method="PUT")
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return {"status": getattr(resp, "status", 200), "size": len(data)}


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
    p.add_argument("--gpurun-base-url", default=None, help="gpurun base URL for upload/register/publish")
    p.add_argument("--token", default=None, help="global management credential for gpurun publish APIs (not the per-worker runtime token)")
    p.add_argument("--upload", action="store_true", help="Upload bundle archive via gpurun upload-url")
    p.add_argument("--register", action="store_true", help="Register workflow version metadata in gpurun")
    p.add_argument("--publish", action="store_true", help="Publish workflow version in gpurun")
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

    if report.get("blocking_count", 0) and (args.upload or args.register or args.publish):
        msg = f"blocking confirmations present ({report['blocking_count']}); refusing remote upload/register/publish until resolved"
        if args.json:
            print(json.dumps({"ok": False, "mode": "blocked", "message": msg, **report}, ensure_ascii=False, indent=2))
        else:
            print(f"[BLOCKED] {msg}")
            for i, c in enumerate(report["confirmations"], 1):
                if c.get("severity") == "blocking":
                    print(f"  - [{c['severity']}] {c['message']}")
        raise SystemExit(2)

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
        build_archive=True,
    )
    out = {
        "ok": True,
        "mode": "applied",
        "workflow_id": result.workflow_id,
        "version": result.version,
        "slug": result.slug,
        "bundle_dir": str(result.bundle_dir),
        "index_path": str(result.index_path),
        "archive_path": str(result.archive_path) if result.archive_path else None,
        "archive_sha256": result.archive_sha256,
        "archive_size_bytes": result.archive_size_bytes,
        "confirmations_acknowledged": len(report["confirmations"]),
    }

    base = (args.gpurun_base_url or "").rstrip("/")
    token = args.token
    if (args.upload or args.register or args.publish) and not (base and token):
        raise SystemExit("--gpurun-base-url and --token are required for --upload/--register/--publish")

    if args.upload:
        if not result.archive_path:
            raise SystemExit("archive was not built")
        signed = _http_json("POST", f"{base}/api/internal/workflow-bundles/upload-url", token, {
            "workflow_id": result.workflow_id,
            "version": result.version,
            "filename": result.archive_path.name,
            "content_type": "application/octet-stream",
        })
        upload_url = str(signed.get("url") or "")
        object_key = str(signed.get("object_key") or "")
        if not upload_url or not object_key:
            raise SystemExit(f"upload-url response missing url/object_key: {signed}")
        put = _http_put_bytes(upload_url, result.archive_path.read_bytes())
        out["upload"] = {"object_key": object_key, "put": put, "url_expires_at": signed.get("expiresAt")}
        out["bundle_uri"] = object_key

    if args.register:
        bundle_meta = json.loads((result.bundle_dir / "bundle.json").read_text(encoding="utf-8"))
        resources = json.loads((result.bundle_dir / "resources.json").read_text(encoding="utf-8")) if (result.bundle_dir / "resources.json").is_file() else {}
        models = json.loads((result.bundle_dir / "models.json").read_text(encoding="utf-8")) if (result.bundle_dir / "models.json").is_file() else []
        if isinstance(models, dict) and isinstance(models.get("models"), list):
            models = models["models"]
        payload = {
            "workflow_id": result.workflow_id,
            "slug": result.slug,
            "version": result.version,
            "name": args.title or result.slug,
            "description": args.description or None,
            "comfy_line": "0.49",
            "status": "active",
            "bundle_uri": out.get("bundle_uri") or str(result.bundle_dir),
            "bundle_sha256": result.archive_sha256 or bundle_meta.get("archive_sha256") or "",
            "bundle_size_bytes": result.archive_size_bytes,
            "resources": resources,
            "models": models,
            "is_latest": True,
        }
        out["register"] = _http_json("POST", f"{base}/api/internal/workflow-bundles/register", token, payload)

    if args.publish:
        out["publish"] = _http_json("POST", f"{base}/api/internal/workflow-bundles/{result.workflow_id}/{result.version}/publish", token, {})

    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"[APPLIED] bundle={out['bundle_dir']}")
        print(f"index={out['index_path']}")
        if out.get("archive_path"):
            print(f"archive={out['archive_path']} sha256={out.get('archive_sha256')}")
        if out.get("bundle_uri"):
            print(f"uploaded bundle_uri={out['bundle_uri']}")
        if out.get("register"):
            print("registered: ok")
        if out.get("publish"):
            print("published: ok")
        if not (args.upload or args.register or args.publish):
            print("published: local bundle index updated (worker can reuse via WORKFLOW_BUNDLE_LOCAL_DIR)")


if __name__ == "__main__":
    main()
