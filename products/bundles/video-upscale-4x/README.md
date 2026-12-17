# 视频 4x 超分与缩放

- workflow_id: `V7WF_05_超分_4x`
- version: `1.0.0`
- bundle directory: `products/bundles/video-upscale-4x`
- classification: `B`
- runtime image: `product/workflow-worker-wd261202:v0.1-wd261202`

## 工作流功能

读取视频，用 4x-UltraSharp 模型逐帧超分，再用 lanczos 缩放到目标分辨率，最后合成为 H.264 MP4。

**输出：** 视频文件，默认前缀 `v7wf/up`，格式 `video/h264-mp4`。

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
claims = {"job_id":"demo-001","run_id":"run-001","workflow_id":"V7WF_05_超分_4x","workflow_version":"1.0.0","iat":int(time.time()),"exp":int(time.time())+3600,"nonce":"demo"}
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
    "workflow_id":"V7WF_05_超分_4x",
    "workflow_version":"1.0.0",
    "workflow_ref":"local",
    "params":{"video": "up_in.mp4", "upscale_model": "4x-UltraSharp.pth", "per_batch": 4, "precision": "float16", "width": 1106, "height": 1920, "fps": 24, "format": "video/h264-mp4"},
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
| `video` | `up_in.mp4` | 输入视频文件名，需在 ComfyUI input 目录可访问。 |
| `force_rate` | 24 | 加载视频时强制帧率，0 表示保持原始。 |
| `frame_load_cap` | 0 | 最多加载帧数，0 表示不限制；调试时建议设小值。 |
| `skip_first_frames` | 0 | 跳过开头帧数。 |
| `select_every_nth` | 1 | 每隔 N 帧取 1 帧，1 表示全取。 |
| `upscale_model` | `4x-UltraSharp.pth` | 超分模型文件名。 |
| `per_batch` | 4 | 超分每批处理张数，降低可省显存。 |
| `precision` | `float16` | 推理/计算精度，如 float16、bf16。 |
| `width` | 1106 | 输出宽度（像素）。Flux2 新版会同步更新 latent 与 scheduler。 |
| `height` | 1920 | 输出高度（像素）。Flux2 新版会同步更新 latent 与 scheduler。 |
| `crop` | `disabled` | 缩放时的裁剪策略。 |
| `fps` | 24 | 输出视频帧率。 |
| `format` | `video/h264-mp4` | 输出视频封装格式。 |
| `filename_prefix` | `v7wf/up` | 输出文件名前缀。 |

## 模型与依赖

| 模型文件 | 目标路径 | sha256 |
|---|---|---|
| `4x-UltraSharp.pth` | `upscale_models/4x-UltraSharp.pth` | `a5812231fc936b42af08a5edba784195495d303d5b3248c24489ef0c4021fe01` |

## 输入文件约定

- 输入视频硬编码为 `up_in.mp4`（可通过 API 参数覆盖）。
- 输出默认固定为 1106x1920，源比例不同时需同步改 `width/height`。

## 排障

- `healthz` 返回 `degraded`：查看 ComfyUI 日志；模型目录 `/models` 是否可写。
- 状态停在 `downloading_models`：检查 HF/ModelScope 网络；`MODEL_SOURCE_ORDER` 默认 `hf,modelscope,oss`。
- 状态停在 `running`：`GET /internal/jobs/<job_id>` 查看 `error.details`；显存不足时降低 `batch_size`、`per_batch`、`width/height` 或 `length`。
- 找不到输入文件：把文件放进容器 `/input`（可用 `-v $(pwd)/inputs:/input` 挂载），`params` 里填相对文件名。
- 找不到模型：确认 `/models/<子目录>` 下有对应文件；sha256 未锁定的源生产前需自行校验。


## Web 调试要点

Web 调试先用 `frame_load_cap=8` 跑几帧；显存不足时降低 `per_batch`。
