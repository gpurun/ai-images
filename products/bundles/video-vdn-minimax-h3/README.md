# VDN MiniMax H3 Video

服务型 bundle：使用 `ghcr.io/gpurun/product/video-vdn-minimax-h3:v1` 启动 VDN-H3 视频生成服务。该 bundle 使用镜像自带 vdn-serve 运行时，不通过 `workflow-worker` 调度。

## 功能

- OpenVDN VDN-H3 混合注意力视频生成。
- SGLang Diffusion 多 GPU 模式与 Diffusers 单卡模式。
- 支持 T2VA、I2VA、FL2VA、L2VA、Ref2VA-like。
- 输出带音频的 mp4 文件到 `/output`。

## 启动

```bash
cd products/bundles/video-vdn-minimax-h3
cp .env.example .env
HF_TOKEN=hf_xxx AUTO_DOWNLOAD_WEIGHTS=1 ./run.sh up
./run.sh logs
```

单卡 24GB 场景可使用 `SERVE_MODE=diffusers`、`OFFLOAD_DIT=1`。

## API 调试

SGLang 模式：

```bash
curl -fsS http://localhost:30010/health
curl -X POST http://localhost:30010/generate \
  -H "Content-Type: application/json" \
  -d '{"prompt":"a quiet forest at sunrise","num_frames":345,"num_inference_steps":8}'
```

Diffusers 模式：

```bash
curl -fsS http://localhost:8000/health
curl -X POST http://localhost:8000/generate \
  -H "Content-Type: application/json" \
  -d '{"prompt":"a quiet forest at sunrise","num_frames":345,"num_inference_steps":9,"seed":42}'
```

下载输出：`GET /download/{filename}`。完整参数见 `params.json` / `schema.json`，环境变量见 `.env.example`。

## 模型

- 来源：`OpenVDN/vdn-minimax-h3`。
- 容器目标：`/models/ckpts`，宿主机默认 `./models/ckpts`。
- 布局：`h3-base`、`stage-b-step-2000`、`stage-dmd-step-250`。
- 详细清单：`models.json`，sha256 未固定。

## 文件

- `docker-compose.yaml`、`run.sh`
- `bundle.json`、`manifest.json`
- `README.md`、`params.json`、`schema.json`、`models.json`

原产品：`products/video-vdn-minimax-h3`。
