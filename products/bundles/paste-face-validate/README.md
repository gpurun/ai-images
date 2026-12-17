# 贴脸图像合成验证（无模型）

- workflow_id: `WD261202_贴脸验证工作流`
- version: `1.0.0`
- bundle directory: `products/bundles/paste-face-validate`
- classification: `A`
- runtime image: `product/workflow-worker-wd261202:v0.1-wd261202`

## 工作流功能

加载底图、人脸图与遮罩图，用 ImageCompositeMasked 把人脸按指定坐标贴到底图并按红色通道遮罩融合。无模型推理，适合做worker/ComfyUI链路冒烟。

**输出：** 图片文件，默认前缀 `WD261202/paste_test`。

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
claims = {"job_id":"demo-001","run_id":"run-001","workflow_id":"WD261202_贴脸验证工作流","workflow_version":"1.0.0","iat":int(time.time()),"exp":int(time.time())+3600,"nonce":"demo"}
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
    "workflow_id":"WD261202_贴脸验证工作流",
    "workflow_version":"1.0.0",
    "workflow_ref":"local",
    "params":{"base_image": "WD261202_paste_base.png", "face_image": "WD261202_paste_face.png", "mask_image": "WD261202_paste_mask.png", "mask_channel": "red", "x": 288, "y": 112, "resize_source": false},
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
| `base_image` | `WD261202_paste_base.png` | 贴脸合成底图文件名。 |
| `face_image` | `WD261202_paste_face.png` | 人脸/口型参考图文件名。 |
| `mask_image` | `WD261202_paste_mask.png` | 贴脸合成遮罩图文件名。 |
| `mask_channel` | `red` | 遮罩读取通道，如 red。 |
| `x` | 288 | 人脸图粘贴到左上角的 x 像素坐标。 |
| `y` | 112 | 人脸图粘贴到左上角的 y 像素坐标。 |
| `resize_source` | false | 粘贴前是否缩放源图到目标尺寸。 |
| `filename_prefix` | `WD261202/paste_test` | 输出文件名前缀。 |

## 模型与依赖

本工作流不需要 worker 下载模型文件。

## 输入文件约定

- A 类工作流：无模型、无 custom_nodes。
- `resize_source=false` 时人脸图尺寸必须与粘贴区域预期一致。

## 排障

- `healthz` 返回 `degraded`：查看 ComfyUI 日志；模型目录 `/models` 是否可写。
- 状态停在 `downloading_models`：检查 HF/ModelScope 网络；`MODEL_SOURCE_ORDER` 默认 `hf,modelscope,oss`。
- 状态停在 `running`：`GET /internal/jobs/<job_id>` 查看 `error.details`；显存不足时降低 `batch_size`、`per_batch`、`width/height` 或 `length`。
- 找不到输入文件：把文件放进容器 `/input`（可用 `-v $(pwd)/inputs:/input` 挂载），`params` 里填相对文件名。
- 找不到模型：确认 `/models/<子目录>` 下有对应文件；sha256 未锁定的源生产前需自行校验。


## Web 调试要点

Web 调试重点看 mask 对齐和 `x/y` 坐标；这是确定性合成，适合先跑通再测模型工作流。
