# Qwen3.8 Flash Next

服务型 bundle：使用 `ai-images/qwen3.8-flash-next:sglang-latest` 启动 Qwen3.8-Flash-Next OpenAI 兼容 API。该 bundle 使用镜像自带 LLM 运行时，不通过 `workflow-worker` 调度。

## 功能

- 默认模型：`Qwen/Qwen3.8-Flash-Next`。
- SGLang 服务，默认单卡 TP1，131072 上下文。
- 支持 reasoning parser 与 tool-call parser。
- 原产品还提供 vLLM 与 Ollama 方案；Ollama 官方标签为 125B-A6B GGUF，与 HF FP8 模型口径不同，使用时需确认模型形态。

## 启动

```bash
cd products/bundles/qwen3-8-flash-next
cp .env.example .env
./run.sh up
./run.sh logs
```

## API 调试

```bash
curl -fsS http://localhost:30000/v1/models
curl -X POST http://localhost:30000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"Qwen3.8-Flash-Next","messages":[{"role":"user","content":"Draft a short product announcement."}],"temperature":0.6}'
```

默认值见 `params.json` / `schema.json`；环境变量见 `.env.example`。

## 模型

- 主来源：`Qwen/Qwen3.8-Flash-Next`。
- 可选 GGUF：`unsloth/Qwen3.8-Flash-Next-GGUF`。
- 详细清单：`models.json`，sha256 未固定。

## 文件

- `docker-compose.yaml`、`run.sh`
- `bundle.json`、`manifest.json`
- `README.md`、`params.json`、`schema.json`、`models.json`

原产品：`products/qwen3.8-flash-next`。
