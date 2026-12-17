# MiniMax H3 首尾帧生视频

- workflow_id: `V7WF_06_首尾帧_H3`
- version: `1.0.0`
- bundle directory: `products/bundles/minimax-h3-first-last-frame`
- classification: `B`
- runtime image: `product/workflow-worker-wd261202:v0.1-wd261202`

## 工作流功能

加载首帧与尾帧图片，用 MiniMaxH3ImageToVideo 生成一段过渡视频，无音频输出。

**输出：** 视频文件，默认前缀 `v7wf/flf2v`。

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
claims = {"job_id":"demo-001","run_id":"run-001","workflow_id":"V7WF_06_首尾帧_H3","workflow_version":"1.0.0","iat":int(time.time()),"exp":int(time.time())+3600,"nonce":"demo"}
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
    "workflow_id":"V7WF_06_首尾帧_H3",
    "workflow_version":"1.0.0",
    "workflow_ref":"local",
    "params":{"prompt": "a smooth camera push-in between two portraits", "first_frame": "flf_first.png", "last_frame": "flf_last.png", "width": 608, "height": 1056, "length": 96, "seed": 0, "steps": 20, "fps": 24},
    "output":{"scheme":"none"},
    "timeout_seconds":1800,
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
| `prompt` | `%PROMPT%` | 正向提示词/生成指令，替换工作流中的占位符或固定文本。 |
| `first_frame` | `flf_first.png` | 首尾帧视频的首帧图片。 |
| `last_frame` | `flf_last.png` | 首尾帧视频的尾帧图片。 |
| `width` | 608 | 输出宽度（像素）。Flux2 新版会同步更新 latent 与 scheduler。 |
| `height` | 1056 | 输出高度（像素）。Flux2 新版会同步更新 latent 与 scheduler。 |
| `length` | 96 | 生成视频帧数。 |
| `seed` | 0 | 随机种子，固定后可复现结果。Flux/H3 新版对应 noise_seed。 |
| `steps` | 20 | 采样步数，越大越精细但更慢。 |
| `scheduler` | `simple` | 调度器名称，如 simple。 |
| `denoise` | 1 | 去噪强度，1.0 表示完全重生成。 |
| `sampler` | `euler` | 采样器名称，如 euler。 |
| `fps` | 24 | 输出视频帧率。 |
| `filename_prefix` | `v7wf/flf2v` | 输出文件名前缀。 |

## 模型与依赖

| 模型文件 | 目标路径 | sha256 |
|---|---|---|
| `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | `diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors` | `e889202c41dafb67b10d67b97f0d8541508036a6090af23425a5c2615d03c47a` |
| `minimax_h3_video_vae_fp16.safetensors` | `vae/minimax_h3_video_vae_fp16.safetensors` | `7c1f131492e7eddacaac9069a61b81bdd39de5cc96561e677c5eab1cdce5e522` |
| `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | `text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | `35a88d51044231fe332301d7a62aa81e3f2cba62febeb446e2c1e3e0ef76f2c6` |

## 输入文件约定

- 依赖 `comfyui-minimax-h3-audio-T8` 与 3 个 H3 模型（不含 audio VAE）。
- 首尾帧构图差异过大会影响过渡质量。

## 排障

- `healthz` 返回 `degraded`：查看 ComfyUI 日志；模型目录 `/models` 是否可写。
- 状态停在 `downloading_models`：检查 HF/ModelScope 网络；`MODEL_SOURCE_ORDER` 默认 `hf,modelscope,oss`。
- 状态停在 `running`：`GET /internal/jobs/<job_id>` 查看 `error.details`；显存不足时降低 `batch_size`、`per_batch`、`width/height` 或 `length`。
- 找不到输入文件：把文件放进容器 `/input`（可用 `-v $(pwd)/inputs:/input` 挂载），`params` 里填相对文件名。
- 找不到模型：确认 `/models/<子目录>` 下有对应文件；sha256 未锁定的源生产前需自行校验。


## Web 调试要点

Web 调试先确认首/尾帧都能加载；建议先用 `length=24` 做快速验证。
