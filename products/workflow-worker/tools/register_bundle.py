#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import urllib.request


def _http_json(method: str, url: str, token: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"authorization": f"Bearer {token}"}
    if data is not None:
        headers["content-type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
        body = resp.read().decode("utf-8", errors="replace")
    return json.loads(body) if body else {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Register (and optionally upload/publish) a workflow bundle to gpurun")
    ap.add_argument("--gpurun-base-url", required=True, help="e.g. https://gpurun.example.com")
    ap.add_argument("--token", required=True, help="global management credential for gpurun publish APIs (not the per-worker runtime token)")
    ap.add_argument("--bundle-dir", required=True)
    ap.add_argument("--upload", action="store_true", help="Upload archive via upload-url before register")
    ap.add_argument("--publish", action="store_true")
    args = ap.parse_args(argv)

    base = args.gpurun_base_url.rstrip("/")
    d = Path(args.bundle_dir)
    bundle = json.loads((d / "bundle.json").read_text(encoding="utf-8"))
    resources = json.loads((d / "resources.json").read_text(encoding="utf-8")) if (d / "resources.json").is_file() else {}
    models = json.loads((d / "models.json").read_text(encoding="utf-8")) if (d / "models.json").is_file() else []
    if isinstance(models, dict) and isinstance(models.get("models"), list):
        models = models["models"]

    workflow_id = bundle["workflow_id"]
    version = bundle["version"]
    bundle_uri = str(d)

    out: dict = {"workflow_id": workflow_id, "version": version}
    if args.upload:
        archive_name = bundle.get("archive_file")
        if not archive_name:
            raise SystemExit("bundle.json missing archive_file; rebuild bundle")
        archive = d.parent / archive_name
        signed = _http_json("POST", f"{base}/api/internal/workflow-bundles/upload-url", args.token, {
            "workflow_id": workflow_id, "version": version, "filename": archive.name, "content_type": "application/octet-stream",
        })
        req = urllib.request.Request(signed["url"], data=archive.read_bytes(), headers={"content-type": "application/octet-stream"}, method="PUT")
        with urllib.request.urlopen(req, timeout=300) as resp:  # noqa: S310
            out["upload"] = {"status": getattr(resp, "status", 200), "object_key": signed.get("object_key")}
        bundle_uri = str(signed.get("object_key") or bundle_uri)

    payload = {
        "workflow_id": workflow_id,
        "slug": bundle.get("slug") or workflow_id,
        "version": version,
        "name": bundle.get("title") or bundle.get("slug") or workflow_id,
        "comfy_line": "0.49",
        "status": "active",
        "bundle_uri": bundle_uri,
        "bundle_sha256": bundle.get("archive_sha256") or bundle.get("sha256") or "",
        "bundle_size_bytes": bundle.get("archive_size_bytes"),
        "resources": resources,
        "models": models,
        "is_latest": True,
    }
    out["register"] = _http_json("POST", f"{base}/api/internal/workflow-bundles/register", args.token, payload)
    if args.publish:
        out["publish"] = _http_json("POST", f"{base}/api/internal/workflow-bundles/{workflow_id}/{version}/publish", args.token, {})
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
