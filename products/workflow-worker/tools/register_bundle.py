#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import urllib.request


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Register a local workflow bundle to gpurun internal API")
    ap.add_argument("--register-url", required=True)
    ap.add_argument("--token", required=True)
    ap.add_argument("--bundle-dir", required=True)
    args = ap.parse_args(argv)

    d = Path(args.bundle_dir)
    bundle = json.loads((d / "bundle.json").read_text(encoding="utf-8"))
    resources = json.loads((d / "resources.json").read_text(encoding="utf-8")) if (d / "resources.json").is_file() else {}
    models = json.loads((d / "models.json").read_text(encoding="utf-8")) if (d / "models.json").is_file() else []
    payload = {
        "workflow_id": bundle.get("workflow_id"),
        "slug": bundle.get("slug") or bundle.get("workflow_id"),
        "version": bundle.get("version"),
        "name": bundle.get("title") or bundle.get("slug") or bundle.get("workflow_id"),
        "comfy_line": "0.49",
        "status": "active",
        "bundle_uri": str(d),
        "bundle_sha256": bundle.get("sha256") or "",
        "bundle_size_bytes": None,
        "resources": resources,
        "models": models,
        "is_latest": True,
    }
    req = urllib.request.Request(args.register_url, data=json.dumps(payload).encode("utf-8"), headers={"content-type": "application/json", "authorization": f"Bearer {args.token}"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        body = resp.read().decode("utf-8", errors="replace")
    print(body)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
