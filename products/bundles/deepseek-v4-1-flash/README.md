# DeepSeek V4.1 Flash

服务型 bundle：使用 `ai-images/deepseek-v4-1-flash:sglang-latest` 启动 SGLang OpenAI 兼容 API。该 bundle 使用镜像自带 LLM 运行时，不通过 `workflow-worker` 调度。

## 功能

- DeepSeek-V4.1 671B MoE + MLA，FP8 W8A8。
- SGLang 服务，默认 8 卡 TP8 + EP8。
- 默认上下文 1,048,576 tokens。
- 健康检查与 OpenAI 兼容 chat/completions。

## 启动

```bash
cd products/bundles/deepseek-v4-1-flash
cp .env.example .env
./run.sh up
./run.sh logs
```

权重来自 `deepseek-ai/DeepSeek-V4.1`，首次运行前需准备 HF 缓存或在 `.env` 中设置 `HF_TOKEN`。

## API 调试

```bash
curl -fsS http://localhost:30000/v1/models
curl -X POST http://localhost:30000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"DeepSeek-V4.1-Flash","messages":[{"role":"user","content":"Explain MLA in one sentence."}],"temperature":0.6}'
```

参数默认值见 `params.json` / `schema.json`；并行、上下文、KV cache 等环境变量见 `.env.example`。原产品还支持 vLLM 与 Ollama/GGUF，本 bundle 默认 SGLang 路径。

## 模型

- 主来源：`deepseek-ai/DeepSeek-V4.1`。
- 可选 GGUF：`vcruz305/DeepSeek-V4.1-Flash-GGUF`。
- 详细清单：`models.json`，sha256 未固定。

## 文件

- `docker-compose.yaml`、`run.sh`
- `bundle.json`、`manifest.json`
- `README.md`、`params.json`、`schema.json`、`models.json`

原产品：`products/deepseek-v4.1-flash`。
