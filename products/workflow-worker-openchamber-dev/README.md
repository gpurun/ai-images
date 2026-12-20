# workflow-worker-openchamber-dev (local dev image)

Dev image layering on `product/workflow-worker-wd261202:v0.1-wd261202`:

- Keeps ComfyUI Web UI (`8188`) and Worker API (`8080`)
- Adds OpenChamber (`4096`) for remote dev workspace
- Uses s6-overlay to manage multiple processes
- Compresses baked custom nodes at build time (`/opt/comfyui-assets/custom_nodes.tar.zst`) and unpacks them at container startup into `/opt/ComfyUI/custom_nodes`

## Build

```bash
docker build -f products/workflow-worker-openchamber-dev/Dockerfile -t product/workflow-worker-openchamber-dev:local .
```

## Run (local smoke)

```bash
docker run --rm --name oc-dev \
  -p 4096:4096 -p 8188:8188 -p 8080:8080 \
  -e ENABLE_OPENCHAMBER=1 -e ENABLE_COMFYUI=1 -e ENABLE_WORKER_API=1 \
  -e OPENCHAMBER_UI_PASSWORD=devpass \
  product/workflow-worker-openchamber-dev:local
```

Open:
- OpenChamber: http://127.0.0.1:4096
- ComfyUI: http://127.0.0.1:8188

## Notes

- This first build is based on an existing WD261202 image that already contains expanded custom nodes in lower layers. The startup-unpack contract is enforced, but total image size may not shrink until custom nodes are archived in the same layer that produces them.
- For GPU inference validation run with `--gpus all` and mount `/models`.
