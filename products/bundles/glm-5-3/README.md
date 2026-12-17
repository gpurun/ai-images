# GLM 5.3

服务型 bundle：使用 `ai-images/glm-5.3:sglang-latest` 启动 SGLang OpenAI 兼容 API。该 bundle 使用镜像自带 LLM 运行时，不通过 `workflow-worker` 调度。

## 功能

- `zai-org/GLM-5.3`，744B total / 40B active MoE，FP8。
- 默认 8 卡 TP8 + EP8，1M 上下文。
- 支持 reasoning parser 与 tool-call parser。

## 启动

```bash
cd products/bundles/glm-5-3
cp .env.example .env
./run.sh up
./run.sh logs
```

权重来自 `zai-org/GLM-5.3`，需预留约 600GB 磁盘空间；可通过 `HF_TOKEN` 和 `HF_CACHE_DIR` 管理下载缓存。

## API 调试

```bash
curl -fsS http://localhost:30000/v1/models
curl -X POST http://localhost:30000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"GLM-5.3","messages":[{"role":"user","content":"Write a Python function for binary search."}],"temperature":0.6}'
```

参数默认值见 `params.json` / `schema.json`；`TP_SIZE`、`EP_SIZE`、`CONTEXT_LENGTH`、`REASONING_PARSER`、`TOOL_CALL_PARSER` 等见 `.env.example`。原产品还提供 vLLM 与 Ollama 方案，本 bundle 默认 SGLang。

## 模型

- 主来源：`zai-org/GLM-5.3`。
- 可选 GGUF：`unsloth/GLM-5.3-GGUF`。
- 详细清单：`models.json`，sha256 未固定。

## 文件

- `docker-compose.yaml`、`run.sh`
- `bundle.json`、`manifest.json`
- `README.md`、`params.json`、`schema.json`、`models.json`

原产品：`products/glm-5.3`。
