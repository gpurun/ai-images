# MiniMax H3 参考图生视频（含音频）

- workflow_id: `V7WF_03_出片_H3`
- version: `1.0.0`
- bundle directory: `products/bundles/minimax-h3-ref-to-video`
- classification: `B`
- runtime image: `product/workflow-worker-wd261202:v0.1-wd261202`

## 工作流功能

4 张参考图 + 文本提示词驱动 MiniMax H3 生成视频，同时解码视频 latent 与音频 latent，最终封装为带音频的视频。

**输出：** 视频文件，默认前缀 `v7wf/h3`，format=auto。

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
claims = {"job_id":"demo-001","run_id":"run-001","workflow_id":"V7WF_03_出片_H3","workflow_version":"1.0.0","iat":int(time.time()),"exp":int(time.time())+3600,"nonce":"demo"}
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
    "workflow_id":"V7WF_03_出片_H3",
    "workflow_version":"1.0.0",
    "workflow_ref":"local",
    "params":{"prompt": "a woman walks slowly in the rain, camera follows gently", "ref_image_1": "ref_1.png", "ref_image_2": "ref_2.png", "ref_image_3": "ref_3.png", "ref_image_4": "ref_4.png", "width": 608, "height": 1056, "length": 96, "seed": 0, "steps": 20, "fps": 24},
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
| `width` | 608 | 输出宽度（像素）。Flux2 新版会同步更新 latent 与 scheduler。 |
| `height` | 1056 | 输出高度（像素）。Flux2 新版会同步更新 latent 与 scheduler。 |
| `length` | 96 | 生成视频帧数。 |
| `ref_image_size` | `match` | 参考图尺寸策略，默认 match。 |
| `ref_image_1` | `ref_1.png` | 第 1 张参考图，需已放入 ComfyUI input 目录。 |
| `ref_image_2` | `ref_2.png` | 第 2 张参考图，需已放入 ComfyUI input 目录。 |
| `ref_image_3` | `ref_3.png` | 第 3 张参考图，需已放入 ComfyUI input 目录。 |
| `ref_image_4` | `ref_4.png` | 第 4 张参考图，需已放入 ComfyUI input 目录。 |
| `seed` | 0 | 随机种子，固定后可复现结果。Flux/H3 新版对应 noise_seed。 |
| `steps` | 20 | 采样步数，越大越精细但更慢。 |
| `scheduler` | `simple` | 调度器名称，如 simple。 |
| `denoise` | 1 | 去噪强度，1.0 表示完全重生成。 |
| `sampler` | `euler` | 采样器名称，如 euler。 |
| `fps` | 24 | 输出视频帧率。 |
| `filename_prefix` | `v7wf/h3` | 输出文件名前缀。 |

## 模型与依赖

| 模型文件 | 目标路径 | sha256 |
|---|---|---|
| `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | `diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors` | `e889202c41dafb67b10d67b97f0d8541508036a6090af23425a5c2615d03c47a` |
| `minimax_h3_video_vae_fp16.safetensors` | `vae/minimax_h3_video_vae_fp16.safetensors` | `7c1f131492e7eddacaac9069a61b81bdd39de5cc96561e677c5eab1cdce5e522` |
| `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | `text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | `35a88d51044231fe332301d7a62aa81e3f2cba62febeb446e2c1e3e0ef76f2c6` |
| `minimax_h3_audio_vae_fp32.safetensors` | `vae/minimax_h3_audio_vae_fp32.safetensors` | `8e505d95dd1561d47abd43d4238fd40d9bb1ae9e147ed0a4cba778d76ae4db48` |

## 输入文件约定

- 模型总量约 35GB+，四个 H3 模型均已填 sha256/size。
- 依赖 custom node `comfyui-minimax-h3-audio-T8`。

## 排障

- `healthz` 返回 `degraded`：查看 ComfyUI 日志；模型目录 `/models` 是否可写。
- 状态停在 `downloading_models`：检查 HF/ModelScope 网络；`MODEL_SOURCE_ORDER` 默认 `hf,modelscope,oss`。
- 状态停在 `running`：`GET /internal/jobs/<job_id>` 查看 `error.details`；显存不足时降低 `batch_size`、`per_batch`、`width/height` 或 `length`。
- 找不到输入文件：把文件放进容器 `/input`（可用 `-v $(pwd)/inputs:/input` 挂载），`params` 里填相对文件名。
- 找不到模型：确认 `/models/<子目录>` 下有对应文件；sha256 未锁定的源生产前需自行校验。


## Web 调试要点

Web 调试先确认 MiniMaxH3* 节点可用、视频 VAE 与音频 VAE 不混用；先用 `length=24` 跑短片验证链路。
