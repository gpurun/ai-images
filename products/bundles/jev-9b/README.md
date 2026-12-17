# JEV 9B

服务型 bundle：使用 `ai-images/jev-9b:vllm-latest` 启动 JEV 决策与对话服务。该 bundle 使用镜像自带 vLLM 运行时，不通过 `workflow-worker` 调度。

## 功能

- `autotrust/JEV-9B`，Qwen3.5-9B 底座 + System 1 LoRA + 24 槽决策头。
- `POST /v1/decide` 支持 `choice`、`noul`、`score`。
- `POST /v1/chat/completions` 提供 System 2 对话。
- 文本模式默认单卡；视觉模式需额外下载 Qwen3.5-9B 视觉底座并设置 `JEV_DECIDE_SCRIPT`。

## 启动

文本模式：

```bash
cd products/bundles/jev-9b
cp .env.example .env
huggingface-cli download autotrust/JEV-9B --local-dir ./models/JEV-9B
./run.sh up
./run.sh logs
```

视觉模式需额外下载 `Qwen/Qwen3.5-9B` revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a` 到 `./models/Qwen3.5-9B`，并把 `MODEL_PATH`、`JEV_DECIDE_SCRIPT` 指向视觉配置；详见原产品 README 的 `docker-compose.vllm-vl.yaml`。

## API 调试

```bash
curl -fsS http://localhost:8000/v1/models
curl -fsS http://localhost:8000/v1/decide/info
curl -X POST http://localhost:8000/v1/decide \
  -H "Content-Type: application/json" \
  -d '{"kind":"choice","state":"User clicked help twice.","question":"Should we show onboarding?","options":["yes","no"]}'
curl -X POST http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"autotrust/JEV-9B","messages":[{"role":"user","content":"Summarize the state."}],"chat_template_kwargs":{"enable_thinking":false}}'
```

默认值见 `params.json` / `schema.json`，环境变量见 `.env.example`。

## 模型

- 主来源：`autotrust/JEV-9B`。
- 视觉底座：`Qwen/Qwen3.5-9B`，revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a`。
- 容器目标：`/models/JEV-9B`、`/models/Qwen3.5-9B`。
- 详细清单：`models.json`，sha256 未固定。

## 文件

- `docker-compose.yaml`、`run.sh`
- `bundle.json`、`manifest.json`
- `README.md`、`params.json`、`schema.json`、`models.json`

原产品：`products/jev-9b`。
