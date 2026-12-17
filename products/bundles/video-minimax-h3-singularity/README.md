# MiniMax H3 Singularity Video

服务型 bundle：使用 `ghcr.io/gpurun/product/video-minimax-h3-singularity:v1` 启动 MiniMax-H3 Singularity ComfyUI 服务。该 bundle 使用镜像自带 ComfyUI 运行时，不通过 `workflow-worker` 调度。

## 功能

- MiniMax-H3 社区微调模型。
- 支持 T2V、I2V、Ref2V、V2V，默认提供 `ref2va` 检查点。
- ComfyUI Web UI 与 Prompt API。
- 权重不预置在镜像内，可自动下载或外部挂载。

## 启动

```bash
cd products/bundles/video-minimax-h3-singularity
cp .env.example .env
HF_TOKEN=hf_xxx AUTO_DOWNLOAD_WEIGHTS=1 ./run.sh up
./run.sh logs
```

下载完成后可设置 `AUTO_DOWNLOAD_WEIGHTS=0`。

## Web 与 API 调试

```bash
curl -fsS http://localhost:8188/system_stats
```

打开 `http://localhost:8188` 加载 MiniMax H3 工作流。脚本调用使用 `POST /prompt`，请求体需为 ComfyUI API 格式 workflow。本 bundle 不含业务 workflow；可参考 `products/bundles/minimax-h3-ref-to-video`、`minimax-h3-first-last-frame`、`minimax-h3-lipsync` 中的工作流，并确认节点版本兼容。

常用参数：workflow 类型、prompt、seed、帧数、采样步数；默认值见 `params.json` / `schema.json`，环境变量见 `.env.example`。

## 模型

- 扩散模型：`WarmBloodAban/Minimax-h3_Singularity`，默认文件 `Minimax-h3_Singularity_ref2va_v1.3_Pruned_w4a8.safetensors`。
- 文本编码器与 VAE：`Comfy-Org/MiniMax-H3`。
- 容器目标目录：`/models/diffusion_models`、`/models/text_encoders`、`/models/vae`。
- 详细清单：`models.json`，sha256 未固定。

## 文件

- `docker-compose.yaml`、`run.sh`
- `bundle.json`、`manifest.json`
- `README.md`、`params.json`、`schema.json`、`models.json`

原产品：`products/video-minimax-h3-singularity`。
