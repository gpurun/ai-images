# gpurun <-> workflow-worker API 规范（v1，canonical）

> 状态：已确认（2026-12-20）。系统未上线，按本规范直接实现，不保留兼容层。
> 
> 目的：定义 `ai-images/products/workflow-worker` 与 `gpurun`（apps/gpus / 控制面）之间的交互契约，支撑“开发后一句话打包发布 -> 按 workflow_id/version 复用执行”。
> 
> 边界：worker 只负责工作流执行；**不包含价格/支付/退款/余额/账单字段**。计费与鉴权在 gpurun。

## 1. 角色

- **gpurun（控制面 / apps/gpus）**：用户/鉴权、计费、工作流目录与版本登记、模型/Bundle 元数据、任务调度、回调接收、结果查询。
- **workflow-worker（数据面 / 执行镜像）**：拉取 bundle、下载模型（HF/ModelScope/OSS）、绑定 params、调用本地 ComfyUI、上传结果、回调状态。
- **OpenChamber dev 镜像**：开发调试 ComfyUI 工作流并产出 API workflow JSON；可调用打包工具/内部接口生成 bundle。

## 2. 核心对象

### 2.1 Workflow Bundle（可复用执行单元）

目录（一个版本不可变）：

```text
<slug>/<version>/
  bundle.json
  workflow.json          # ComfyUI API prompt 格式（执行）
  params.json            # params -> node_id/input 绑定（复用关键）
  schema.json            # 对外输入输出说明
  models.json            # 模型清单（name/target/sha256/sources）
  resources.json         # category/gpu/timeout/class_types/custom_nodes
  custom_nodes.txt
  README.md
```

`index.json`（本地/仓库索引）：
```json
{"bundles":[{"workflow_id":"...","version":"1.0.0","slug":"...","path":"<slug>/1.0.0","category":"image","model_count":3,"custom_nodes":[]}]}
```

### 2.2 复用调用（业务侧概念）

用户/业务侧最终只传：
```json
{"workflow_id":"my-flow","workflow_version":"1.0.0","params":{"prompt":"...","seed":42}}
```

## 3. gpurun -> worker（内部调度 API）

worker 暴露内网 API（默认 `:8080`，仅内网）。gpurun 调用。

### 3.1 健康检查
`GET /healthz`

响应：
```json
{"status":"ok|degraded","comfyui_ready":true,"cache_writable":true,"version":"0.1.0"}
```

### 3.2 创建执行任务
`POST /internal/jobs`（内网；当配置 `WORKFLOW_WORKER_CREDENTIAL` 时需 `Authorization: Bearer <WORKFLOW_WORKER_CREDENTIAL>`）

请求（`JobCreate`，`extra=forbid`）：
```json
{
  "job_id": "job_xxx",
  "run_id": "run_xxx",
  "workflow_id": "my-flow",
  "workflow_version": "1.0.0",
  "workflow_ref": "my-flow@1.0.0",
  "params": {"prompt": "a cat", "seed": 42},
  "output": {"scheme":"presigned_put","url":"https://...","result_path":"runs/run_xxx/"},
  "timeout_seconds": 900,
  "callback_url": "https://gpurun.internal/api/internal/workflow-runs/run_xxx/callback",
  "token": "<HMAC signed token>"
}
```

约束：
- 禁止字段（出现即 422）：`amount/price/currency/refund/quote_id/payment_token/billing/unit_price/total_price`。
- `token` 为 HMAC-SHA256 签名（见 3.6）。

响应：
```json
{"job_id":"job_xxx","status":"queued"}
```

### 3.3 查询任务
`GET /internal/jobs/{job_id}` -> `JobRecord`

`status`：`queued|downloading_workflow|downloading_models|running|uploading|succeeded|failed|cancelled`

### 3.4 取消任务
`POST /internal/jobs/{job_id}/cancel` -> `JobRecord`

### 3.5 预同步 bundle（可选）
`POST /internal/workflows/sync`（当配置 `WORKFLOW_WORKER_CREDENTIAL` 时需 `Authorization: Bearer <WORKFLOW_WORKER_CREDENTIAL>`）
```json
{"workflow_id":"my-flow","version":"1.0.0","workflow_ref":"...","sha256":"..."}
```
响应：本地路径/是否缓存。用于提前拉包/预热。

### 3.6 本地开发打包（内部/开发）
`POST /internal/workflows/package`（需 worker 配置 `WORKFLOW_BUNDLE_LOCAL_DIR`；当配置 `WORKFLOW_WORKER_CREDENTIAL` 时需 `Authorization: Bearer <WORKFLOW_WORKER_CREDENTIAL>`）
```json
{
  "workflow_id":"my-flow","version":"1.0.0","slug":"my-flow",
  "title":"My Flow","category":"image","gpu":"24GB+","timeout_seconds":900,
  "workflow": { "...ComfyUI API workflow..." },
  "expose_params":["prompt","seed"],"custom_nodes":[],"model_overrides":[],
  "update_index": true
}
```
响应：`bundle_dir/index_path/files`。用于 OpenChamber/CI 一键打包发布到本地 bundle root。**非 gpurun 生产发布路径**。

### 3.7 Job Token（HMAC，canonical）
算法：HMAC-SHA256，secret=`WORKFLOW_JOB_HMAC_SECRET`（两侧一致）。  
claims（canonical JSON，key 排序）：
```json
{"exp":1735689600,"job_id":"run_xxx","run_id":"run_xxx","workflow_id":"wf_xxx","workflow_version":"1.0.0"}
```
token = `base64url(canonical_json)` + `.` + `base64url(hmac_sha256(secret, payload_part))`。

校验：签名、`exp`、claims 与 body `job_id/run_id/workflow_id/workflow_version` 一致；禁止价格/支付字段。
参考实现：`worker/api/auth.py`。

## 4. worker -> gpurun（控制面 API，worker 主动调用）

均使用 `Authorization: Bearer <WORKFLOW_WORKER_CREDENTIAL>`。

### 4.1 获取 Bundle 元数据
`GET {GPUS_EXTERNAL_API_BASE}/api/internal/workflow-bundles/{workflow_id}/{version}`

worker 可接受的响应字段（任一形式）：
```json
{
  "download_url": "https://.../bundle.tar.zst",
  "sha256": "<optional>",
  "size_bytes": 12345,
  "bundle": {"download_url": "...", "sha256": "..."}
}
```
- `download_url/url/bundle.download_url` 至少一个。
- bundle 内容为目录打包（tar/zip）；解包后需包含 `workflow.json`（或 loader 可识别结构）。

### 4.2 获取模型清单（可选但推荐）
`GET {GPUS_EXTERNAL_API_BASE}/api/internal/workflow-bundles/{workflow_id}/{version}/models`

响应（任一）：
```json
{"models":[{"name":"x.safetensors","sha256":"...","target":"diffusion_models/x.safetensors","sources":{"hf":{...},"modelscope":{...},"oss":{...}}}]}
```
或数组 `[...]`。未提供时 worker 回退 bundle 内 `models.json`。

### 4.3 任务状态回调
`POST {GPUS_EXTERNAL_API_BASE}/api/internal/workflow-runs/{run_id}/callback`（`callback_url` 也可由任务 body 指定）

请求见 3.4（canonical envelope）。gpurun 必须幂等处理终态回调。
- worker 指数退避重试（默认最多 5 次）。
- gpurun 按 `run_id + terminal status` 幂等；running 回调可重复。

### 4.4 结果下载地址（内部，可选）
`GET {GPUS_EXTERNAL_API_BASE}/api/internal/workflow-runs/{run_id}/result-url`
- 用于 worker/控制面取结果 zip 的短时效签名 GET（不暴露价格/支付）。

## 5. gpurun 需提供的发布/登记 API（供平台/CI 调用）

用于“打包后发布到可复用目录”。（v1 已落地 internal API，命名/字段保持 canonical。）

### 5.1 上传 bundle（推荐：对象存储）
`POST /api/internal/workflow-bundles/upload-url`
```json
{"workflow_id":"my-flow","version":"1.0.0","filename":"1.0.0.tar.zst","content_type":"application/octet-stream"}
```
响应：`{url, expiresAt, object_key, driver, method:"PUT"}`。CI/工具将 `tar.zst` PUT 到 `url`，然后用 `object_key` 作为 `bundle_uri` 登记。

### 5.2 登记 workflow 版本（元数据）
`POST /api/internal/workflow-bundles/register`
```json
{
  "workflow_id":"my-flow","slug":"my-flow","version":"1.0.0",
  "name":"My Flow","comfy_line":"0.49","status":"active",
  "bundle_uri":"workflow-bundles/my-flow/1.0.0/1.0.0.tar.zst",
  "bundle_sha256":"<sha256>","bundle_size_bytes":12345,
  "resources":{"category":"image","gpu":"24GB+","timeout_seconds":900},
  "models":[{"name":"model.safetensors","target":"diffusion_models/model.safetensors"}],
  "is_latest":true
}
```
行为：upsert workflow definition + version；`is_latest=true` 时将同 workflow 其它版本标记为非 latest。

### 5.3 发布版本
`POST /api/internal/workflow-bundles/{workflow_id}/{version}/publish`
- 将版本置为 `active/is_latest`，并将 definition 置为 `active`。

### 5.4 发布包内容（最小）
- `workflow.json`（ComfyUI API prompt graph）
- `schema.json` / `params.json`（参数 schema + node bindings，供 worker 注入）
- `models.json`（模型名/target/sha256/sources）
- `resources.json` / `bundle.json`（元信息，含 archive sha256/size）
- `custom_nodes.txt`（可选）
- `README.md`（可选）

说明：tar.zst/tar.gz/zip 均可；推荐 `tar.zst`。sha256 以 DB 登记值为准，同时写入 `bundle.json.archive_sha256`。

## 6. 一句话发布流程（推荐）

1. 开发者在 ComfyUI 调通 -> 导出 API `workflow.json`。
2. 运行 plan：`release_workflow.py ...`（无 `--yes`）查看确认项；无确认项或确认后继续。
3. 确认后 apply：`release_workflow.py ... --yes` 生成 bundle + 更新 index。
4. 平台/CI 将 bundle 目录打包上传并调用 gpurun “登记/发布” API（5.x）。
5. 业务侧只传 `workflow_id/version/params` 发起运行；gpurun 鉴权计费后调用 worker `/internal/jobs`。

## 7. 安全与约束

- worker/gpurun 内部接口仅内网；Bearer/HMAC secret 通过环境变量注入。
- 价格/支付/退款/余额/用户身份等字段禁止进入 worker job payload / callback / bundle。
- bundle 版本不可变；变更发布新 version。
- 模型大文件不入镜像/不入 bundle 包体（只放 manifest）；由 worker 按 manifest 缓存下载。
