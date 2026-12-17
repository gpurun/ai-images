# Qwen3-TTS 自定义音色配音

- workflow_id: `V7WF_09_台词配音_Qwen3TTS`
- version: `1.0.0`
- bundle directory: `products/bundles/qwen3-tts-custom-voice`
- classification: `B`
- runtime image: `product/workflow-worker-wd261202:v0.1-wd261202`

## 工作流功能

使用 FB_Qwen3TTSCustomVoice 将文本合成为语音，保存为音频文件。支持音色、语言、风格指令、随机种子等参数。

**输出：** 音频文件，默认前缀 `v7wf/tts`。

## 快速开始

### 1) Worker API 模式（推荐自动化调用）

在本目录执行：

```bash
./run.sh
```

这会启动容器里的 ComfyUI（`:8188`）和 Worker API（`:8080`），并把当前目录挂载为 `WORKFLOW_BUNDLE_LOCAL_DIR`。

健康检查：

```bash
curl http://127.0.0.1:8080/healthz
curl http://127.0.0.1:8080/internal/workflows
```

生成 HMAC token（默认密钥为 `dev-secret`，与 `run.sh` 一致）：

```bash
python3 - <<'PY'
import base64, hashlib, hmac, json, time
secret = "dev-secret"
claims = {"job_id":"demo-001","run_id":"run-001","workflow_id":"V7WF_09_台词配音_Qwen3TTS","workflow_version":"1.0.0","iat":int(time.time()),"exp":int(time.time())+3600,"nonce":"demo"}
body = base64.urlsafe_b64encode(json.dumps(claims, separators=(",",":"), sort_keys=True).encode()).rstrip(b"=").decode()
sig = base64.urlsafe_b64encode(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
print(body + "." + sig)
PY
```

提交任务：

```bash
curl -s http://127.0.0.1:8080/internal/jobs \
  -H 'Content-Type: application/json' \
  -d '{
    "job_id":"demo-001",
    "run_id":"run-001",
    "workflow_id":"V7WF_09_台词配音_Qwen3TTS",
    "workflow_version":"1.0.0",
    "workflow_ref":"local",
    "params":{"text": "这雨下了整整一夜，你还是来了。我等了你三年，今天必须把话说清楚。", "speaker": "Vivian", "language": "Chinese", "model_choice": "1.7B", "device": "cuda", "precision": "bf16", "seed": 20261129, "max_new_tokens": 2048},
    "output":{"scheme":"none"},
    "timeout_seconds":900,
    "token":"<上一步输出的 token>"
  }'
```

查询状态与结果：

```bash
curl http://127.0.0.1:8080/internal/jobs/demo-001
```

`output.scheme="none"` 表示结果只留在容器 `/output`，适合本地调试；生产可改为 `presigned_put` 并提供 `url`。

### 2) ComfyUI Web 页面调试

```bash
./run-ui.sh
```

打开 `http://127.0.0.1:8188`。`serve` 模式会按 `WORKFLOW_ID`/`WORKFLOW_VERSION` 先把 bundle 的模型下载好，并把 workflow 安装到 ComfyUI 用户 workflow 目录。

> 注意：仓库里的 `workflow.json` 是 ComfyUI **API prompt 格式**（顶层是节点 ID），便于接口调用；Web UI 画布可能需要同等节点的 UI 版 workflow。若画布不能直接显示，请用 API 方式调参执行，Web 页面主要用于确认模型/节点加载状态和查看输出。

也可以直接调用 ComfyUI API（绕过 worker，不下载模型，需模型已就位）：

```bash
python3 -c 'import json; wf=json.load(open("workflow.json")); print(json.dumps({"prompt":wf}))' > /tmp/prompt.json
curl -s http://127.0.0.1:8188/prompt -H 'Content-Type: application/json' -d @/tmp/prompt.json
```

## 参数调整

Worker API 的 `params` 字段使用下方英文名（由 `params.json` 绑定到具体 ComfyUI 节点）。未传的参数保持工作流默认值。

| 参数 | 默认值 | 说明 |
|---|---|---|
| `text` | `这雨下了整整一夜，你还是来了。我等了你三年，今天必须把话说清楚。` | 要合成的文字内容。 |
| `speaker` | `Vivian` | 音色名称，需与节点支持列表一致。 |
| `model_choice` | `1.7B` | TTS 模型规格，如 1.7B。 |
| `device` | `cuda` | 推理设备，如 cuda/cpu。 |
| `precision` | `bf16` | 推理/计算精度，如 float16、bf16。 |
| `language` | `Chinese` | 文本语言，如 Chinese。 |
| `seed` | 20261129 | 随机种子，固定后可复现结果。Flux/H3 新版对应 noise_seed。 |
| `instruct` | `` | 额外的语气/风格指令。 |
| `max_new_tokens` | 2048 | 生成音频的最大 token 数。 |
| `filename_prefix` | `v7wf/tts` | 输出文件名前缀。 |

## 模型与依赖

本工作流不需要 worker 下载模型文件。

## 输入文件约定

- 模型权重由 ComfyUI-Qwen3-TTS 节点首次使用时自动下载，`models.json` 为空。
- 离线环境需预置 `Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice` 与 `Qwen/Qwen3-TTS-Tokenizer-12Hz`。

## 排障

- `healthz` 返回 `degraded`：查看 ComfyUI 日志；模型目录 `/models` 是否可写。
- 状态停在 `downloading_models`：检查 HF/ModelScope 网络；`MODEL_SOURCE_ORDER` 默认 `hf,modelscope,oss`。
- 状态停在 `running`：`GET /internal/jobs/<job_id>` 查看 `error.details`；显存不足时降低 `batch_size`、`per_batch`、`width/height` 或 `length`。
- 找不到输入文件：把文件放进容器 `/input`（可用 `-v $(pwd)/inputs:/input` 挂载），`params` 里填相对文件名。
- 找不到模型：确认 `/models/<子目录>` 下有对应文件；sha256 未锁定的源生产前需自行校验。


## Web 调试要点

Web 调试先确认 Qwen3-TTS 节点安装并完成首次模型下载；`speaker/language` 必须使用节点支持的值。
