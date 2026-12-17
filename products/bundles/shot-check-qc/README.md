# 视频穿帮/镜头质量检测

- workflow_id: `V7WF_11_穿帮检测`
- version: `1.0.0`
- bundle directory: `products/bundles/shot-check-qc`
- classification: `B`
- runtime image: `product/workflow-worker-wd261202:v0.1-wd261202`

## 工作流功能

用 MRShotCheck 检测模糊、暗场、亮场、闪烁、人脸数异常等穿帮问题，输出预览图和文本报告。

**输出：** 预览图（前缀 `mr_qa/shot_preview`）和报告（前缀 `mr_qa/shot_report`）。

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
claims = {"job_id":"demo-001","run_id":"run-001","workflow_id":"V7WF_11_穿帮检测","workflow_version":"1.0.0","iat":int(time.time()),"exp":int(time.time())+3600,"nonce":"demo"}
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
    "workflow_id":"V7WF_11_穿帮检测",
    "workflow_version":"1.0.0",
    "workflow_ref":"local",
    "params":{"video": "mr_lip_male_00001_.mp4", "blur_thresh": 0.0, "dark_thresh": 22, "bright_thresh": 236, "flash_thresh": 45.0, "max_faces": 3, "expect_face": true, "draw_preview": true},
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
| `video` | `mr_lip_male_00001_.mp4` | 输入视频文件名，需在 ComfyUI input 目录可访问。 |
| `force_rate` | 0 | 加载视频时强制帧率，0 表示保持原始。 |
| `frame_load_cap` | 0 | 最多加载帧数，0 表示不限制；调试时建议设小值。 |
| `skip_first_frames` | 0 | 跳过开头帧数。 |
| `select_every_nth` | 1 | 每隔 N 帧取 1 帧，1 表示全取。 |
| `blur_thresh` | 0.0 | 模糊检测阈值。 |
| `dark_thresh` | 22 | 暗场判定阈值。 |
| `bright_thresh` | 236 | 亮场判定阈值。 |
| `flash_thresh` | 45.0 | 闪烁检测阈值。 |
| `max_faces` | 3 | 允许的最大人脸数。 |
| `expect_face` | true | 是否期望画面中出现人脸。 |
| `max_frames` | 0 | 最大检测帧数，0 表示全部。 |
| `draw_preview` | true | 是否绘制可视化预览。 |
| `report_prefix` | `mr_qa/shot_report` | 质检报告文件名前缀。 |
| `preview_prefix` | `mr_qa/shot_preview` | 质检预览图文件名前缀。 |

## 模型与依赖

本工作流不需要 worker 下载模型文件。

## 输入文件约定

- 依赖 `ComfyUI-MRV7QA` 与 VHS。
- 无模型文件依赖。

## 排障

- `healthz` 返回 `degraded`：查看 ComfyUI 日志；模型目录 `/models` 是否可写。
- 状态停在 `downloading_models`：检查 HF/ModelScope 网络；`MODEL_SOURCE_ORDER` 默认 `hf,modelscope,oss`。
- 状态停在 `running`：`GET /internal/jobs/<job_id>` 查看 `error.details`；显存不足时降低 `batch_size`、`per_batch`、`width/height` 或 `length`。
- 找不到输入文件：把文件放进容器 `/input`（可用 `-v $(pwd)/inputs:/input` 挂载），`params` 里填相对文件名。
- 找不到模型：确认 `/models/<子目录>` 下有对应文件；sha256 未锁定的源生产前需自行校验。


## Web 调试要点

Web 调试用已知问题样本逐项校准阈值；`blur_thresh=0.0` 需结合节点语义确认是否为关闭/极敏感。
