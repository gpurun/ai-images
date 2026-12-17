# Qwen-Image-2.1 Diffusers API 48G

服务型 bundle：使用 `ghcr.io/gpurun/product/image-qwen-image-21-diffusers-48g:v1` 启动 BF16 full 精度的 FastAPI 图像生成服务。该 bundle 使用镜像自带运行时，不通过 `workflow-worker` 调度。

## 功能

- Qwen-Image-2.1 文生图。
- 48GB+ 显存配置，默认 2048x2048。
- `POST /generate` HTTP API。
- 权重可自动下载或外部挂载。

## 启动

```bash
cd products/bundles/qwen-image-21-diffusers-48g
cp .env.example .env
HF_TOKEN=hf_xxx AUTO_DOWNLOAD_WEIGHTS=1 ./run.sh up
./run.sh logs
```

## API 调试

```bash
curl -fsS http://localhost:8000/health
curl -X POST http://localhost:8000/generate \
  -H "Content-Type: application/json" \
  -d '{"prompt":"a cat on grass, high detail","width":2048,"height":2048,"num_inference_steps":28,"guidance_scale":7.0}'
```

参数说明见 `params.json` / `schema.json`；环境变量见 `.env.example`。

## 模型

- 来源：`Qwen/Qwen-Image-2.1`，revision `main`。
- 容器目标：`/models`，宿主机默认 `./models`。
- 详细清单：`models.json`，sha256 未固定。

## 文件

- `docker-compose.yaml`、`run.sh`
- `bundle.json`、`manifest.json`
- `README.md`、`params.json`、`schema.json`、`models.json`

原产品：`products/image-qwen-image-21-diffusers-48g`。
