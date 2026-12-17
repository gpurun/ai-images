# JEV 27B VL

服务型 bundle：使用 `ai-images/jev-27b-vl:vllm-latest` 启动 JEV 决策与视觉问答服务。该 bundle 使用镜像自带 vLLM 运行时，不通过 `workflow-worker` 调度。

## 功能

- `autotrust/JEV-27B-VL`，Qwen3.8-27B 底座 + System 1 LoRA + 决策头。
- `POST /v1/decide`：类型化决策，支持 `choice`、`noul`、`score` 与图像输入。
- `POST /v1/chat/completions`：OpenAI 兼容 System 2 对话，支持图像。
- 默认双卡 TP2，`MAX_NUM_SEQS=8` 为硬约束。

## 启动

```bash
cd products/bundles/jev-27b-vl
cp .env.example .env
huggingface-cli download autotrust/JEV-27B-VL --local-dir ./models/JEV-27B-VL
./run.sh up
./run.sh logs
```

模型必须落盘到本地目录，因为服务需要 `${MODEL_PATH}/adapter_vllm` 与 `serve_decide.py`。

## API 调试

```bash
curl -fsS http://localhost:8000/v1/models
curl -fsS http://localhost:8000/v1/decide/info
curl -X POST http://localhost:8000/v1/decide \
  -H "Content-Type: application/json" \
  -d '{"kind":"choice","state":"The user is comparing two plans.","question":"Which plan should be shown first?","options":["plan_a","plan_b"]}'
curl -X POST http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"autotrust/JEV-27B-VL","messages":[{"role":"user","content":"Describe this image."}]}'
```

图像输入示例与更多字段见原产品 README；默认值见 `params.json` / `schema.json`，环境变量见 `.env.example`。

## 模型

- 来源：`autotrust/JEV-27B-VL`。
- 容器目标：`/models/JEV-27B-VL`。
- 详细清单：`models.json`，sha256 未固定。

## 文件

- `docker-compose.yaml`、`run.sh`
- `bundle.json`、`manifest.json`
- `README.md`、`params.json`、`schema.json`、`models.json`

原产品：`products/jev-27b-vl`。
