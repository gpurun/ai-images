# WD261202 Workflow Worker

`workflow-worker` 定制镜像：在 `engine/comfyui:v0.49.0-torch2.8` 基线之上加入 WD261202 所需 custom nodes，并打包 `products/workflow-worker/workflow-bundles/`（WD 工作流标准化转换产物），用于“固定镜像 + 动态加载 workflow/模型”。

## Included custom nodes (baked)

- `ComfyUI-KJNodes` (`3775437`)
- `ComfyUI-Qwen-TTS` (`f8f029f`)
- `ComfyUI-Qwen3-TTS` (`17c22ad`)
- `ComfyUI-VideoHelperSuite` (`775ae69`)
- `comfyui-minimax-h3-audio-T8` (`dc35b4e`)
- `rgthree-comfy` (`bc48c6a`)
- local: `ComfyUI-MRV7QA` (from WD261202 backup), `websocket_image_save.py`

## Build

```bash
./scripts/build.sh products/workflow-worker-wd261202
# or
docker build -f products/workflow-worker-wd261202/Dockerfile -t product/workflow-worker-wd261202:v0.1-wd261202 .
```

## Smoke (local bundle mode)

```bash
docker run --rm -p 8080:8080 -p 8188:8188 \
  -e WORKFLOW_BUNDLE_LOCAL_DIR=/opt/worker/workflow-bundles \
  -e DATABASE_URL=sqlite+aiosqlite:////var/lib/worker/worker.db \
  -v /path/models:/models \
  product/workflow-worker-wd261202:v0.1-wd261202
```

Then list bundles: `GET /internal/workflows` (shows WD261202 converted bundles and A/B classification).

## Notes

- Dynamic at runtime: workflow bundle + model weights only. Custom nodes/deps stay in image.
- B-class workflows still need verified model sources/sha256 and real ComfyUI/GPU smoke before production.
- H3-T8/Qwen3-TTS/VHS may need extra model placement/compatibility checks on the target base image.
