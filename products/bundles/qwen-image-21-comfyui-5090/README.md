# Qwen-Image-2.1 ComfyUI 5090

服务型 bundle：使用 `ghcr.io/gpurun/product/image-qwen-image-21-comfyui-5090:v1` 启动 RTX 5090 优化的 ComfyUI 服务。该 bundle 使用镜像自带运行时，不通过 `workflow-worker` 调度。

## 功能

- Qwen-Image-2.1 文生图与图像编辑。
- BF16 精度，默认 1536x1536。
- ComfyUI Web UI 与 Prompt API。
- 权重可自动下载或外部挂载。

## 启动

```bash
cd products/bundles/qwen-image-21-comfyui-5090
cp .env.example .env
HF_TOKEN=hf_xxx AUTO_DOWNLOAD_WEIGHTS=1 ./run.sh up
./run.sh logs
```

下载完成后将 `AUTO_DOWNLOAD_WEIGHTS=0`。

## Web 与 API 调试

```bash
curl -fsS http://localhost:8188/system_stats
```

打开 `http://localhost:8188` 配置工作流。脚本调用使用 `POST /prompt`，请求体需为 ComfyUI API 格式 workflow；可参考 `products/bundles/qwen-image-txt2img/workflow.json`。

参数默认值见 `params.json` / `schema.json`；环境变量见 `.env.example`。

## 模型

- 来源：`Qwen/Qwen-Image-2.1`，revision `main`。
- 容器目标：`/models`，宿主机默认 `./models`。
- 详细清单：`models.json`。
- sha256 未固定。

## 文件

- `docker-compose.yaml`、`run.sh`
- `bundle.json`、`manifest.json`
- `README.md`、`params.json`、`schema.json`、`models.json`

原产品：`products/image-qwen-image-21-comfyui-5090`。
