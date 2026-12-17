# Qwen-Image-2.1 ComfyUI 4090 24G

服务型 bundle：使用 `ghcr.io/gpurun/product/image-qwen-image-21-comfyui-4090-24g:v1` 启动带模型加载能力的 ComfyUI 服务。该 bundle 是自带运行时的镜像产品，不通过 `workflow-worker` 的 `/internal/jobs` 执行。

## 功能

- Qwen-Image-2.1 文生图与图像编辑。
- 24GB 显存优化：FP8/GGUF 量化、默认 1024x1024。
- ComfyUI Web UI 与 Prompt API。
- 模型权重不预置在镜像内，可自动下载或外部挂载。

## 启动

```bash
cd products/bundles/qwen-image-21-comfyui-4090-24g
cp .env.example .env
HF_TOKEN=hf_xxx AUTO_DOWNLOAD_WEIGHTS=1 ./run.sh up
./run.sh logs
```

首次下载 `Qwen/Qwen-Image-2.1` 到 `./models` 后，可把 `AUTO_DOWNLOAD_WEIGHTS` 改回 `0` 复用本地权重。

## Web 与 API 调试

```bash
curl -fsS http://localhost:8188/system_stats
```

打开 `http://localhost:8188` 可加载或编辑 ComfyUI 工作流。脚本方式调用 `POST /prompt` 时必须提供 ComfyUI API 格式的完整 workflow；本目录不含业务 workflow，可复用仓库中 `qwen-image-txt2img` 的 `workflow.json` 并按节点版本调整。

参数默认值与API字段见 `params.json` / `schema.json`。常用环境变量见 `.env.example`：`COMFYUI_PORT`、`HF_TOKEN`、`AUTO_DOWNLOAD_WEIGHTS`、`MODELS_DIR`、`OUTPUT_DIR`、`INPUT_DIR`。

## 模型

- 来源：`Qwen/Qwen-Image-2.1`，revision `main`。
- 容器目标：`/models`，宿主机默认 `./models`。
- 详细清单：`models.json`。
- 当前仓库没有固定 sha256，生产环境建议对下载后的文件做校验并写入 `models.json`。

## 文件

- `docker-compose.yaml`：服务编排。
- `run.sh`：`up`、`down`、`logs`、`pull`。
- `bundle.json` / `manifest.json`：bundle 元数据。
- `README.md` / `params.json` / `schema.json` / `models.json`：使用与参数说明。

原产品：`products/image-qwen-image-21-comfyui-4090-24g`。
