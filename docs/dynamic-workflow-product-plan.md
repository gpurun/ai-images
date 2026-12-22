# 动态工作流执行镜像 + gpurun 工作流运行方案（现行）

> 核心原则：**计费和计价不在 worker 镜像里。**
> `workflow-worker` 镜像只负责“按给定工作流和模型把任务跑出来”；价格、支付、余额、账单、退款由 gpurun（`apps/gpus`）负责。
> 本文只描述当前 v2（worker 主动 claim）方案；历史 v1（gpurun 主动 dispatch / `/internal/jobs`）内容已移除。

---

## 1. 一句话

**做一个通用执行镜像（ComfyUI + workflow/model loader + worker runtime）；用户在业务侧提交 `workflow_id/version/params`，gpurun 入队并计费，worker 主动 claim 执行，结果回传 gpurun/对象存储。**

角色分工：

- **镜像是厨房**：有灶台、工具、厨师，负责做菜。
- **工作流包是菜谱**：写清楚这道菜怎么做、要什么材料。
- **模型是食材**：要用的时候从仓库拿，用完放回缓存。
- **模型加载器是备菜员**：按清单取料、验货、放到固定货架。
- **gpurun 是前台/收银/调度台**：目录、价格、支付、订单、队列、状态、账单都在这里。
- **用户只跟 gpurun/业务入口打交道**，不直接访问 worker。

---

## 2. 为什么要这样拆

1. **镜像干净**：升级计费规则不需要重做 GPU 镜像。
2. **价格与工作流解耦**：改价不改 workflow bundle。
3. **职责清楚**：执行引擎只管执行，gpurun 才决定用户付多少钱。
4. **安全**：支付/余额/订单数据不进 GPU 容器。
5. **可复用**：同一执行镜像可服务多个业务方/多个计费策略。

> **执行镜像只管执行。gpurun 只管业务与钱。两边通过 run/job 契约和签名凭证通信。**

---

## 3. 核心原则

### 3.1 镜像里没有钱

执行镜像里不允许出现：价格表、报价单、支付密钥、用户余额、订单金额、退款规则、发票信息、用户身份信息。

镜像只知道：跑哪个 workflow/version、参数是什么、需要哪些模型、结果写到哪里、最多跑多久、向谁回报状态。

### 3.2 价格不属于工作流

| 内容 | 放在哪里 |
|---|---|
| ComfyUI 节点连线 | 工作流包 |
| 参数说明 / 绑定 | 工作流包 |
| 依赖模型列表 | 工作流包 |
| 显存/超时要求 | 工作流包 |
| 价格/优惠/余额/订单/账单 | gpurun |

### 3.3 用户不直接访问 worker

用户访问 gpurun/业务入口。worker 只主动访问 gpurun 内部 API（claim/heartbeat/callback/bundle/models），并按 gpurun 返回的 URL 访问对象存储。

### 3.4 一个镜像服务多个工作流

用户/业务侧只传 `workflow_id`（+ `version` + `params`）。gpurun 负责目录、版本、计费与入队；worker 负责按 bundle 执行。

---

## 4. 总体架构（v2）

```text
用户 / 商户 / 管理员
  |
  | 业务入口（apps/web / apps/api / gpurun console）
  v
gpurun（apps/gpus，唯一控制面）
  |-- 登录鉴权 / 权限
  |-- 工作流目录与版本
  |-- 价格 / 报价 / 钱包 / 支付 / 退款
  |-- run/订单/账单/状态聚合
  |-- queued run 入队
  |
  | worker 主动 claim / heartbeat / callback（内网，Bearer worker token）
  v
workflow-worker（同镜像多副本）
  |-- claim queued run
  |-- 下载 workflow bundle（按 gpurun 返回的 download_url）
  |-- 下载/缓存模型（HF → ModelScope → OSS）
  |-- 调用本地 ComfyUI 执行
  |-- 上传结果到对象存储（presigned PUT）
  |-- heartbeat / callback 回报状态
  v
对象存储 / 模型仓库
```

边界：

| 世界 | 负责什么 | 不负责什么 |
|---|---|---|
| gpurun | 用户、价格、支付、订单、退款、队列、状态聚合、结果地址 | 不跑 ComfyUI，不加载模型 |
| workflow-worker | claim、加载工作流/模型、跑任务、上传结果、回报状态 | 不算钱，不收钱，不退款，不认用户身份 |

---

## 5. 镜像设计

### 5.1 镜像分层

```text
bases/cuda-runtime
  -> bases/python-ml
    -> engines/comfyui
      -> products/workflow-worker
```

`products/workflow-worker` 是通用执行 worker。

### 5.2 镜像里放什么

要放：Python/PyTorch/CUDA 运行环境、ComfyUI、通用自定义节点、工作流加载器、模型加载器、结果上传、claim/heartbeat/callback 运行时。

不要放：支付 SDK/密钥、价格表、用户数据、订单数据、工作流硬编码、大模型权重。

### 5.3 镜像依赖

```dockerfile
ARG BASE_IMAGE=engine/comfyui:v0.49.0-torch2.8
FROM ${BASE_IMAGE}
```

---

## 6. 工作流包（Bundle）

工作流包是版本化目录（发布时打成 `tar.zst`，兼容 tar.gz/zip/tar）：

```text
workflows/
  <slug>/
    1.0.0/
      workflow.json        # ComfyUI API 格式工作流（执行用）
      params.json          # params -> 节点输入绑定
      schema.json          # 对外参数说明
      models.json          # 模型清单（来源/sha256/target）
      resources.json       # 显存/超时/并发要求
      custom_nodes.json    # 依赖的自定义节点（机器可读）
      bundle.json          # bundle 元信息
      README.md            # 说明
```

| 文件 | 作用 |
|---|---|
| `workflow.json` | 真正给 ComfyUI 跑的节点图 |
| `params.json` | 用户 params 绑定到节点输入 |
| `schema.json` | 参数说明/默认值/类型 |
| `models.json` | 模型清单（name/target/sha256/size/sources） |
| `resources.json` | GPU/VRAM/超时/并发等资源要求 |
| `custom_nodes.json` | 结构化自定义节点依赖（供程序校验/安装决策） |
| `bundle.json` | 版本、文件清单、归档 sha256/size |
| `README.md` | 给人看的说明 |

### 6.1 `custom_nodes.json` schema（v1）

```json
{
  "schema_version": 1,
  "workflow_id": "V7WF_03_出片_H3",
  "version": "1.0.0",
  "custom_nodes": [
    {
      "name": "comfyui-minimax-h3-audio-T8",
      "required": true,
      "status": "ready",
      "source": "https://github.com/...",
      "ref": "<commit-or-tag>"
    }
  ]
}
```

字段约定：

- `name`：节点包名/标识（必填）。
- `required`：是否必须安装（默认 true）。
- `status`：`ready|verify|unconfirmed|optional`（可选；`verify/unconfirmed` 表示需人工确认）。
- `source/ref`：来源与版本锁（可选，生产建议填写）。
- `notes`：备注（可选）。

打包工具会从 `--custom-node` 或 WD 构建清单生成该文件；名称以 `TODO`/`verify`/`built-in` 开头或包含时会自动标记状态，避免被程序误当成“已就绪节点包名”。

### 6.2 明确移除

旧版 `price.json` 不作为现行格式（价格在 gpurun）；节点依赖使用 `custom_nodes.json`。

---

## 7. 模型动态加载

模型不进镜像；由 worker 按 `models.json` 下载/缓存。

`models.json` 示例（与 worker 实现一致）：

```json
{
  "models": [
    {
      "name": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
      "sha256": "...",
      "target": "diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors",
      "size_bytes": 20970379616,
      "sources": {
        "hf": {"repo_id": "Comfy-Org/MiniMax-H3", "path": "diffusion_models/...", "revision": "main"},
        "modelscope": {"repo_id": "Comfy-Org/MiniMax-H3", "path": "diffusion_models/...", "revision": "master"},
        "oss": {"url": "https://<presigned-or-internal-url>"}
      }
    }
  ]
}
```

worker 行为（`worker/models/fetcher.py`）：

1. 校验 target 必须落在 `WEIGHTS_ROOT` 内。
2. 按 `MODEL_SOURCE_ORDER`（默认 `hf,modelscope,oss`）尝试来源。
3. 命中缓存（sha256/目标文件）则复用；否则下载到临时文件。
4. 校验 sha256（提供时）后原子落盘/写入缓存。
5. 所有必需模型就绪后再执行 ComfyUI。

边界：生产执行不依赖 ComfyUI 缺失模型 UI 下载；来源由 bundle/gpurun 元数据给出，不允许工作流任意 URL 直下。

---

## 8. 现行执行链路（v2）

```text
用户提交 workflow_id/version/params
  -> gpurun 创建 queued run（计费/校验/鉴权在 gpurun）
  -> worker POST /api/internal/workflow-workers/claim（Bearer worker token）
  -> gpurun 原子分配 run，返回 job + bundle/model/上传/callback/heartbeat 信息
  -> worker 下载 bundle（gpurun /workflow-bundles/{id}/{ver}）
  -> worker 下载 models（gpurun /workflow-bundles/{id}/{ver}/models + HF/ModelScope/OSS）
  -> worker 回调 running / 周期 heartbeat
  -> worker 执行 ComfyUI
  -> worker 上传 result.zip（presigned PUT）
  -> worker 回调 succeeded/failed/cancelled
  -> gpurun 更新状态/结算/展示结果
```

关键契约以 `docs/gpurun/gpurun-worker-api-spec.md` 为准；实现见：

- `products/workflow-worker/worker/runtime/poller.py`
- `products/workflow-worker/worker/gpurun/client.py`
- `products/workflow-worker/worker/pipeline/runner.py`
- `products/workflow-worker/worker/callback/client.py`

---

## 9. 任务状态

worker 侧执行阶段（本地 JobStatus）：`queued -> downloading_workflow -> downloading_models -> running -> uploading -> succeeded|failed|cancelled`。

gpurun 侧 run 状态机以 `docs/gpurun/gpurun-worker-api-spec.md` 为准（queued/dispatching/running/succeeded/failed/cancelled/timed_out）。

---

## 10. 数据与存储

| 数据 | 放哪里 | 说明 |
|---|---|---|
| workflow bundle | 对象存储 / gpurun 管理 | 版本化、sha256 |
| 模型缓存 | worker 本地 PVC/磁盘 | 可清理、可复用 |
| 运行结果 | 对象存储 | presigned PUT/GET |
| run/订单/账单/价格 | gpurun DB | 不进 worker |
| worker 本地状态 | SQLite (`/var/lib/worker/worker.db`) | 仅执行侧恢复/排障 |

---

## 11. 安全

- worker 运行时只认 gpurun：`WORKFLOW_WORKER_TOKEN`（per-worker）+ `WORKFLOW_JOB_HMAC_SECRET`（callback/job token）。
- gpurun 按 token hash 反查 worker 归属；请求体身份字段不可信。
- bundle/model 下载地址由 gpurun 返回；模型 target 必须限制在 `WEIGHTS_ROOT`。
- job payload 禁止价格/支付字段（worker schema 显式拒绝）。
- 结果上传使用 gpurun 下发的 presigned PUT。

---

## 12. 仓库落地位置

- 通用 worker：`products/workflow-worker/`
- WD 定制 worker：`products/workflow-worker-wd261202/`
- OpenChamber 开发镜像：`products/workflow-worker-openchamber-dev/`
- workflow bundles：`products/workflow-worker/workflow-bundles/`
- 打包/发布工具：`products/workflow-worker/tools/`
- gpurun 契约：`docs/gpurun/gpurun-worker-api-spec.md`

---

## 13. 验收标准（执行侧）

- 镜像里无 `payment/price/amount/refund` 业务逻辑与密钥。
- worker 能通过 claim/heartbeat/callback 完成一次 run。
- worker 能按 bundle 下载 workflow、按 manifest 下载模型并校验 sha256。
- 模型缓存命中可复用，target 越界被拒绝。
- 结果可上传并由 gpurun 生成可访问下载地址。
- 新增 workflow 只需发布新 bundle/version，不需要重建通用 worker 镜像（除非缺节点/系统依赖）。
