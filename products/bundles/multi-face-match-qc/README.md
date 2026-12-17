# 多角色人脸匹配质检

- workflow_id: `V7WF_12_多角色比脸`
- version: `1.0.0`
- bundle directory: `products/bundles/multi-face-match-qc`
- classification: `B`
- runtime image: `product/workflow-worker-wd261202:v0.1-wd261202`

## 工作流功能

加载两张参考人脸组成 batch，再与待测图中的人脸做匹配，输出标注图和带角色名的报告。

**输出：** 标注图（前缀 `mr_multi/mr_multi`）和报告（前缀 `mr_qa/multi_report`）。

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
claims = {"job_id":"demo-001","run_id":"run-001","workflow_id":"V7WF_12_多角色比脸","workflow_version":"1.0.0","iat":int(time.time()),"exp":int(time.time())+3600,"nonce":"demo"}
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
    "workflow_id":"V7WF_12_多角色比脸",
    "workflow_version":"1.0.0",
    "workflow_ref":"local",
    "params":{"reference_face_1": "h3_ref_guyan_face.png", "reference_face_2": "h3_ref_linxia_face.png", "test_image": "mr_two_faces.png", "names": "顾言,林夏", "threshold": 0.45, "draw_preview": true},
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
| `reference_face_1` | `h3_ref_guyan_face.png` | 工作流参数。 |
| `reference_face_2` | `h3_ref_linxia_face.png` | 工作流参数。 |
| `test_image` | `mr_two_faces.png` | 工作流参数。 |
| `names` | `顾言,林夏` | 多角色名称列表，顺序必须与参考图 batch 顺序一致，逗号分隔。 |
| `threshold` | 0.45 | 人脸相似度阈值，越高越严格。 |
| `max_frames` | 0 | 最大检测帧数，0 表示全部。 |
| `draw_preview` | true | 是否绘制可视化预览。 |
| `report_prefix` | `mr_qa/multi_report` | 质检报告文件名前缀。 |
| `preview_prefix` | `mr_multi/mr_multi` | 质检预览图文件名前缀。 |

## 模型与依赖

| 模型文件 | 目标路径 | sha256 |
|---|---|---|
| `yunet.onnx` | `yunet.onnx` | `未锁定` |
| `face_recognition_sface_2021dec.onnx` | `face_recognition_sface_2021dec.onnx` | `未锁定` |
| `w600k_r50.onnx` | `insightface/models/buffalo_l/w600k_r50.onnx` | `未锁定` |

## 输入文件约定

- `names` 顺序必须与参考图 batch 顺序一致。
- 扩展角色数量需要改 workflow 结构，不能只改 `names`。

## 排障

- `healthz` 返回 `degraded`：查看 ComfyUI 日志；模型目录 `/models` 是否可写。
- 状态停在 `downloading_models`：检查 HF/ModelScope 网络；`MODEL_SOURCE_ORDER` 默认 `hf,modelscope,oss`。
- 状态停在 `running`：`GET /internal/jobs/<job_id>` 查看 `error.details`；显存不足时降低 `batch_size`、`per_batch`、`width/height` 或 `length`。
- 找不到输入文件：把文件放进容器 `/input`（可用 `-v $(pwd)/inputs:/input` 挂载），`params` 里填相对文件名。
- 找不到模型：确认 `/models/<子目录>` 下有对应文件；sha256 未锁定的源生产前需自行校验。


## Web 调试要点

Web 调试先确认参考图顺序与 `names` 对齐；再按场景调整 `threshold`。
