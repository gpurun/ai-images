# gpurun <-> workflow-worker API 规范（v2：worker 主动拉取）

> 状态：**已确认（模型 A）；实现中**。  
> 核心变化：由“gpurun 主动 dispatch 到 worker”改为“worker 主动向 gpurun claim 任务”。  
> 目的：适配多 worker、单 gpurun；gpurun 不维护 worker 地址，不反向连接 worker。
>
> **worker 运行时只和 apps/gpus 通信**（+ 按 gpus 返回的 URL 访问对象存储）。`apps/api` / `apps/web` 属于业务入口/治理链路，只把 run 放进 gpus 队列，不出现在 worker 运行时链路里。见第 6 节。

## 1. 角色

- **gpurun（apps/gpus，唯一控制面）**：目录/版本/报价/计费/run 状态机；暴露内部 API 供 worker 拉取与回报。**worker 运行时唯一对接的平台模块。**
- **workflow-worker（ai-images，多实例）**：主动 claim 任务，拉 bundle/模型，执行 ComfyUI，上传结果，heartbeat/callback。只认 gpus，不知道 apps/api/apps/web/用户是谁。
- **apps/web/apps/api/CI**：业务入口/发布治理/对外 facade；只调 gpus，不直连 worker，不参与 worker 运行时链路。

## 1.5 worker 归属（模型 A：用户自建 worker，已确认）

- 每个 worker 由某个用户/租户部署；gpus 签发**专属 token**，库里只存 hash + hint，明文只在创建/注入时给出。
- 归属字段：`organization_id / user_id / tenant_id`（`tenant_id` 由 `resolveBillingTenantId(organization_id)` 得到），存于 gpus 的 `workflow_worker` 注册表。
- 运行时**只用 token 反查归属**；请求体里的 `worker_id/userId/tenantId` 只作审计参考，不可信。
- claim 只在该 worker 所属组织的 `queued` run 中原子抢占；heartbeat/callback 校验 run 归属与 `worker_id`。
- 全局 `WORKFLOW_WORKER_CREDENTIAL` 只用于 CI/发布治理等管理接口，worker 运行时用专属 token。
- token 轮换/吊销 = 改 `credential_hash`，即刻生效。

## 2. 核心对象

### 2.1 Workflow Bundle（不变）
`workflow.json + params.json + schema.json + models.json + resources.json + bundle.json + custom_nodes.json + README.md`，`tar.zst`（兼容 tar.gz/zip/tar）。

`custom_nodes.json` 为机器可读格式（`schema_version/workflow_id/version/custom_nodes[]`，每项含 `name/required/status/source/ref/notes`）。

### 2.2 复用调用
```json
{"workflow_id":"my-flow","workflow_version":"1.0.0","params":{"prompt":"...","seed":42}}
```

## 3. worker -> gpurun（全部由 worker 主动发起）

统一鉴权：`Authorization: Bearer <该 worker 的专属 token>`（内网）。gpus 反查 `hash(token) -> workflow_worker` 得到 org/user/tenant；请求体身份字段只作审计。

### 3.1 Claim Job
`POST /api/internal/workflow-workers/claim`
```json
{"worker_id":"worker-uuid","comfy_line":"0.4x","capabilities":{"gpus":["24GB+"]},"lease_seconds":60}
```
返回：
```json
{"job":{
  "job_id":"run_xxx","run_id":"run_xxx","workflow_id":"wf","workflow_version":"1.0.0",
  "params":{},
  "output":{"scheme":"presigned_put","url":"https://...","object_key":"workflow-runs/run_xxx/result.zip","result_path":"workflow-runs/run_xxx/result.zip"},
  "timeout_seconds":900,
  "callback_url":"https://<gpus>/api/internal/workflow-runs/run_xxx/callback",
  "heartbeat_url":"https://<gpus>/api/internal/workflow-runs/run_xxx/heartbeat",
  "token":"<base64url.claims>.<base64url.sig>",
  "lease_expires_at":"2026-01-01T00:01:00Z"
}}
```
或 `{"job":null}`。gpus 先由 token 反查归属，**只在该组织的 queued run 中原子抢占** -> dispatching；`worker_id` 必须与 token 绑定记录一致。

### 3.2 Job Token（gpurun 签发，worker 校验）
claims（canonical JSON）：`{"exp":...,"job_id":"...","run_id":"...","workflow_id":"...","workflow_version":"...","worker_id":"...","nonce":"..."}`  
token=`base64url(claims).base64url(hmac_sha256(WORKFLOW_JOB_HMAC_SECRET, claims_part))`。  
worker 校验：签名、exp、body 一致、worker_id 一致。

### 3.3 Heartbeat（续租 + 控制信号）
`POST /api/internal/workflow-runs/{runId}/heartbeat`
```json
{"job_id":"run_xxx","worker_id":"worker-uuid","stage":"running","metrics":{"comfy_prompt_id":"p1"}}
```
返回：`{"ok":true,"desired_state":"running|cancelled","lease_expires_at":"..."}`。  
worker 看到 `cancelled` 时中断 ComfyUI 并上报 cancelled callback。

### 3.4 Callback（状态事实，终态幂等）
`POST /api/internal/workflow-runs/{runId}/callback`
```json
{
  "job_id":"run_xxx","run_id":"run_xxx","worker_job_id":"worker-uuid:run_xxx",
  "status":"running|succeeded|failed|cancelled",
  "stage":"download_bundle|download_models|execute|upload",
  "started_at":"...","finished_at":"...",
  "error":{"code":"...","message":"...","stage":"..."},
  "output":{"scheme":"presigned_put","object_key":"workflow-runs/run_xxx/result.zip","result_path":"workflow-runs/run_xxx/result.zip","primary":"result.zip","files":["..."],"archive":{"format":"zip"}},
  "metrics":{}
}
```
鉴权：必须带 `Authorization: Bearer <该 worker 专属 token>`；配置 `WORKFLOW_JOB_HMAC_SECRET` 时必须带 `x-workflow-signature`（HMAC-SHA256 body）。两者任一失败即 401。

### 3.5 Bundle 元数据
`GET /api/internal/workflow-bundles/{workflowId}/{version}`  
返回：`{workflow_id,version,bundle:{download_url,sha256,size_bytes},download_url,sha256,size_bytes}`。

### 3.6 Model 清单
`GET /api/internal/workflow-bundles/{workflowId}/{version}/models`  
返回：`{"models":[{"name","target","sha256","size_bytes","sources":{"hf":{},"modelscope":{},"oss":{"download_url":"..."}}}]}`。

### 3.7 结果下载地址（可选）
`GET /api/internal/workflow-runs/{runId}/result-url`。

## 4. 发布/治理 API（CI/apps/web，非 worker 运行时）

- `POST /api/internal/workflow-bundles/upload-url`
- `POST /api/internal/workflow-bundles/register`
- `POST /api/internal/workflow-bundles/{workflowId}/{version}/publish`

（参数不变，见 v1；由 gpurun 实现。）

## 5. 状态机

```mermaid
stateDiagram-v2
  [*] --> queued: create run + reserve fees
  queued --> dispatching: worker claim (atomic)
  dispatching --> running: running callback/heartbeat
  running --> succeeded: success callback + capture fees
  running --> failed: failed callback + release fees
  running --> cancelled: cancel requested -> worker sees via heartbeat -> cancelled callback
  dispatching --> cancelled: cancel requested before start
  queued --> cancelled: cancel requested
  dispatching --> timed_out: lease/timeout expired
  running --> timed_out: timeout expired
  timed_out --> [*]
  succeeded --> [*]
  failed --> [*]
  cancelled --> [*]
```

## 6. 时序图（按链路分开）

**worker 运行时只和 apps/gpus 通信。** `apps/api` / `apps/web` 属于业务入口/治理链路，只把 run 放进 gpus 队列，不参与 worker 执行。两条链路时间上解耦，分开画。

### 6.1 链路一：业务入口（apps/api / apps/web -> gpus）
```mermaid
sequenceDiagram
  autonumber
  participant U as 用户/商户/管理员
  participant Entry as apps/api 或 apps/web 或 gpus控制台
  participant G as apps/gpus
  participant DB as DB
  participant OSS as Object Storage

  U->>Entry: 创建 run(workflow_id,version,params)
  Entry->>G: internal create run
  G->>DB: insert run(status=queued) + reserve fees (idempotent)
  G-->>Entry: {run_id,status=queued}
  Entry-->>U: run_id(queued)
  Note over U,G: 结束。run 在队列里等 worker 主动来领,入口层不碰 worker。

  U->>Entry: GET result / cancel
  Entry->>G: get run/result-url / cancel
  G->>DB: read / set cancel_requested
  G->>OSS: presign GET(若已成功)
  G-->>Entry: {resultDownload.url}
  Entry-->>U: resultDownload.url
```

### 6.2 链路二：worker 运行时主流程（worker -> gpus + OSS）
```mermaid
sequenceDiagram
  autonumber
  participant W1 as worker-1
  participant W2 as worker-2
  participant G as apps/gpus
  participant DB as DB
  participant OSS as Object Storage

  Note over W1,W2: 启动: 读配置 + 本地/healthz

  loop poll (所有 worker)
    W1->>G: POST /internal/workflow-workers/claim {worker_id:w1}
    G->>DB: atomic claim queued run -> dispatching + lease + worker_id
    G-->>W1: {job:null} (if none)
    W2->>G: POST /internal/workflow-workers/claim {worker_id:w2}
    G->>DB: atomic claim queued run -> dispatching + lease + worker_id
    G-->>W2: {job:{run_id,token,params,output,bundle ref...}}
  end

  W2->>G: GET /internal/workflow-bundles/{wf}/{ver}
  G-->>W2: {download_url,sha256}
  W2->>OSS: GET bundle
  W2->>G: GET /internal/workflow-bundles/{wf}/{ver}/models
  G-->>W2: {models:[...]}
  W2->>OSS: GET models (hf/modelscope/oss fallback)

  W2->>G: POST /runs/{run}/callback {status:running,...}
  G->>DB: mark running (idempotent)

  loop every 15s while running
    W2->>G: POST /runs/{run}/heartbeat {worker_id,stage}
    G->>DB: extend lease / read cancel flag
    G-->>W2: {desired_state:running|cancelled}
  end

  W2->>W2: execute ComfyUI
  W2->>OSS: PUT result.zip (presigned)
  W2->>G: POST /runs/{run}/callback {status:succeeded,output.object_key,...}
  G->>DB: terminal+idempotent settle (capture fees)
  G-->>W2: 200
```
（全程只有 worker -> gpus、worker -> OSS；无 apps/api、apps/web、用户。）

### 6.3 链路二的分支：取消
```mermaid
sequenceDiagram
  autonumber
  participant U as 用户/管理员(链路一)
  participant G as apps/gpus
  participant DB as DB
  participant W as worker(链路二)

  U->>G: cancel run
  G->>DB: set cancel_requested
  W->>G: POST /runs/{run}/heartbeat
  G-->>W: {desired_state:cancelled}
  W->>W: interrupt ComfyUI prompt
  W->>G: POST /runs/{run}/callback {status:cancelled}
  G->>DB: terminal+release fees (idempotent)
```

### 6.4 链路二的分支：超时/租约丢失
```mermaid
sequenceDiagram
  autonumber
  participant G as apps/gpus scheduler
  participant DB as DB
  participant W as worker

  G->>DB: find running/dispatching runs past timeout/lease
  G->>DB: mark timed_out/cancelled-by-system + release/settle policy
  W->>G: heartbeat (late)
  G-->>W: {desired_state:cancelled}
  W->>G: callback cancelled/failed (ignored if terminal idempotent)
```

### 6.5 发布/治理（CI/运营，非 worker 运行时）
```mermaid
sequenceDiagram
  autonumber
  participant Dev as Dev/CI
  participant Gpus as apps/gpus (internal API)
  participant OSS as Object Storage

  Dev->>Dev: build bundle.tar.zst + sha256
  Dev->>Gpus: POST /api/internal/workflow-bundles/upload-url
  Gpus->>OSS: presign PUT
  Gpus-->>Dev: {url, object_key}
  Dev->>OSS: PUT bundle.tar.zst
  Dev->>Gpus: POST /api/internal/workflow-bundles/register (sha256,size,models,resources)
  Gpus-->>Dev: {ok, version}
  Dev->>Gpus: POST /api/internal/workflow-bundles/{id}/{ver}/publish
  Gpus-->>Dev: {ok}
```

## 7. Worker 本地接口（可选，仅本地/调试）

不再作为 gpurun 调度入口。可保留：
- `GET /healthz`
- （dev）`POST /internal/workflows/package`

生产执行主循环：`claim -> run -> heartbeat/callback`。  \n启动配置：`GPURUN_BASE_URL`、`WORKFLOW_WORKER_TOKEN`、`WORKER_ID`、`POLL_INTERVAL`、`LEASE_SECONDS`。

## 8. 约束

- gpurun 不配置 `WORKFLOW_WORKER_ENDPOINT`；不主动连 worker。
- 每个 worker 有专属 token（模型 A：用户自建 worker），归属 org/user/tenant 由服务端凭据反查，不可跨组织领任务。
- 价格/支付字段禁止进入 worker payload。
- callback 幂等；run 终态不可逆。
- bundle 版本不可变；sha256 以 DB 为准。
