# Qwen3 8B Serving Template

服务型 bundle：使用 `ai-images/qwen3-8-27b:sglang-latest` 启动 Qwen3 OpenAI 兼容 API。该 bundle 使用镜像自带 LLM 运行时，不通过 `workflow-worker` 调度。

## 功能

- 默认模型为 `Qwen/Qwen3-8B`；目录名保留原产品命名，不代表只支持 8B。
- SGLang 服务，默认单卡 TP1，131072 上下文。
- 支持 reasoning parser 与 tool-call parser。
- 原产品还提供 vLLM 与 Ollama 模板，本 bundle 默认 SGLang。

## 启动

```bash
cd products/bundles/qwen3-8-27b
cp .env.example .env
./run.sh up
./run.sh logs
```

切换到 14B/32B 时，需要同时调整 `MODEL_PATH`、`SERVED_MODEL_NAME`、`TP_SIZE` 与显存参数。

## API 调试

```bash
curl -fsS http://localhost:30000/v1/models
curl -X POST http://localhost:30000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"Qwen3-8B","messages":[{"role":"user","content":"Explain the difference between SGLang and vLLM."}],"temperature":0.6}'
```

默认值见 `params.json` / `schema.json`；环境变量见 `.env.example`。

## 模型

- 默认来源：`Qwen/Qwen3-8B`。
- 可选来源：`Qwen/Qwen3-14B`、`Qwen/Qwen3-32B`。
- 详细清单：`models.json`，sha256 未固定。

## 文件

- `docker-compose.yaml`、`run.sh`
- `bundle.json`、`manifest.json`
- `README.md`、`params.json`、`schema.json`、`models.json`

原产品：`products/qwen3-8-27b`。
