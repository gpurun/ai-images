# 动态工作流执行镜像 + 独立计费应用产品方案（人话版）

> 本次升级重点：**计费和计价彻底放到工作流之外。**
> GPU 镜像只负责“按给定工作流和模型把任务跑出来”，不认识价格、不认识订单、不碰支付。
> 价格、支付、余额、账单、退款，全部由单独的业务/计费应用负责。

> **运行时链路已升级（v2，已确认）**：本文第 4/6 节里“业务 API 把任务发给执行镜像 /
> `POST /internal/jobs` / worker 被动态调度”的描述是 v1 历史设计，已被取代。
> 现行模型为 **worker 主动 claim**：用户从 `apps/web`/`apps/api` 提交 -> `apps/gpus` 入队 ->
> worker 主动拉取并执行、回报状态；gpurun 不主动连 worker，worker 运行时也不再暴露
> `/internal/jobs`。以 `docs/gpurun/gpurun-worker-api-spec.md` 和
> `../openroute-cloud/docs/design/workflow/gpurun-worker-alignment-plan.md` 为准。

---

## 0. 一句话讲清楚

**做一个通用执行镜像，里面装好 ComfyUI、工作流加载器和模型加载器；用户只访问一个独立的业务 API；业务 API 先查价、收款、下单，再把“跑哪个工作流、用什么模型、参数是什么”发给执行镜像；镜像跑完把结果放好并汇报状态，收钱退钱的事它一概不管。**

用人话说：

- **镜像是厨房**：有灶台、工具、厨师，负责做菜。
- **工作流包是菜谱**：写清楚这道菜怎么做、要什么材料。
- **模型是食材**：要用的时候从仓库拿，用完放回缓存。
- **模型加载器是备菜员**：按清单取料、验货、放到固定货架；灶台不自己乱跑采购。
- **计费应用是前台点单 + 收银台**：菜单价格、下单、收钱、退款都在这里。
- **用户只跟前台打交道**，不直接跑进厨房。

---

## 1. 为什么要这样改

上一版方案把问价、支付授权、扣费逻辑放进了镜像里的 API 服务。这样虽然能跑通，但有几个明显问题：

1. **镜像不够纯。** 镜像里混了业务代码和支付凭证，升级计费规则要动 GPU 镜像。
2. **价格和工作流绑太紧。** 改个价格还要改工作流包，没必要。
3. **职责不清。** 执行引擎应该只管执行，不该决定用户该付多少钱。
4. **安全压力大。** 支付密钥、用户余额、订单数据放在 GPU 容器里，风险高。
5. **不利于复用。** 同一个执行镜像应该能服务多个业务方、多个计费策略。

所以这次拆开：

> **执行镜像只管执行。计费应用只管钱。两边通过任务 ID 和签名凭证通信。**

---

## 2. 升级后的核心原则

### 2.1 镜像里没有钱

执行镜像里不允许出现这些东西：

- 价格表
- 报价单
- 支付密钥
- 用户余额
- 订单金额
- 退款规则
- 发票信息
- 用户身份信息

镜像只知道：

- 跑哪个工作流版本
- 参数是什么
- 需要哪些模型
- 结果写到哪里
- 这个任务最久能跑多久
- 跑完向谁汇报

### 2.2 价格不属于工作流

工作流包里只放“怎么做”，不放“卖多少钱”。

比如：

| 内容 | 放在哪里 |
|---|---|
| ComfyUI 节点连线 | 工作流包 |
| 参数说明 | 工作流包 |
| 依赖模型列表 | 工作流包 |
| 显存/超时要求 | 工作流包 |
| 价格 | 计费应用 |
| 优惠券/套餐 | 计费应用 |
| 用户余额 | 计费应用 |
| 订单和账单 | 计费应用 |

一句话：**菜谱不写价格，价格写在菜单上。**

### 2.3 用户只访问业务应用

用户不直接访问 GPU 镜像。

用户访问的是：

```text
https://api.example.com/v1/...
```

这是独立计费/业务应用的地址。

GPU 镜像只暴露内网接口，例如：

```text
http://worker.internal:8080/internal/jobs
```

这个接口不对外网开放，只接受业务应用发来的签名任务。

### 2.4 一个镜像服务多个工作流

虽然计费拆出去了，但“一个镜像跑很多工作流”的目标不变。

用户仍然只传：

```json
{
  "workflow_id": "minimax-h3-ref2v"
}
```

业务应用根据 `workflow_id` 查到工作流包、价格和模型要求，然后派给任意一个执行镜像实例。

---

## 3. 总体架构

```text
用户
  |
  | 公开 API：查工作流、问价、提交任务、查结果
  v
业务 / 计费应用（单独应用）
  |
  |-- 登录鉴权
  |-- 工作流目录
  |-- 价格和报价
  |-- 钱包 / 支付 / 预授权
  |-- 订单 / 账单 / 退款
  |-- 任务记录和状态聚合
  |-- 调度：选一个合适的 GPU Worker
  |
  | 内网签名任务：只传工作流、模型、参数、输出位置
  v
工作流执行镜像（Worker，同一个镜像多个副本）
  |
  |-- 动态加载工作流包
  |-- 按需下载并缓存模型
  |-- 调用 ComfyUI 执行
  |-- 上传结果到对象存储
  |-- 汇报任务状态
  v
对象存储 / 共享存储
```

### 两个世界要分清楚

| 世界 | 负责什么 | 不负责什么 |
|---|---|---|
| 业务 / 计费应用 | 用户、价格、支付、订单、退款、调度、结果地址 | 不跑 ComfyUI，不加载模型 |
| 执行镜像 Worker | 加载工作流、加载模型、跑任务、汇报结果 | 不算钱，不收钱，不退款 |

---

## 4. 镜像应该怎么设计

### 4.1 镜像分层

当前仓库已有合适基础，可以继续沿用：

```text
bases/cuda-runtime
  -> bases/python-ml
    -> engines/comfyui
      -> products/workflow-worker
```

建议新镜像命名：

```text
products/workflow-worker
```

含义：**这是一个工作流执行工人，不是计费服务，也不是某个客户专属产品。**

### 4.2 `products/workflow-worker` 里放什么

要放：

- Python / PyTorch / CUDA 运行环境
- ComfyUI
- 通用自定义节点
- 工作流加载器
- 模型加载器
- 内部任务 API 服务
- 结果上传客户端
- 状态回调客户端

不要放：

- 支付 SDK 的密钥
- 价格表
- 用户数据
- 订单数据
- 工作流硬编码
- 大模型权重

### 4.3 镜像依赖示例

```dockerfile
ARG BASE_IMAGE=engine/comfyui:v0.49.0-torch2.8
FROM ${BASE_IMAGE}
```

也就是说，执行镜像直接站在已经升级好的 ComfyUI `v0.49.0` 上，不重复造轮子。

---

## 5. 工作流包怎么设计

工作流包是一份版本化目录，放在对象存储里，由业务应用登记和管理。

```text
workflows/
  minimax-h3-ref2v/
    1.2.0/
      workflow.json          # ComfyUI API 格式工作流
      schema.json            # 参数说明，业务应用用它校验用户输入
      models.json            # 需要哪些模型、版本、hash
      resources.json         # 显存、超时、并发要求
      custom_nodes.txt       # 依赖的自定义节点
      README.md              # 给人看的说明
```

### 5.1 每个文件干什么

| 文件 | 作用 |
|---|---|
| `workflow.json` | 真正给 ComfyUI 跑的节点图 |
| `schema.json` | 告诉用户能传哪些参数 |
| `models.json` | 模型清单（名称、来源、sha256、落盘路径）；供 **Worker 模型加载器程序** 读取，不是 ComfyUI 内置功能 |
| `resources.json` | 告诉调度器需要什么 GPU、能跑多久 |
| `custom_nodes.txt` | 告诉镜像维护者需要内置哪些节点 |
| `README.md` | 说明这个工作流怎么用 |

### 5.2 明确移除的内容

旧版里的 `price.json` **不再放在工作流包里**。

价格改成业务应用里的一条配置：

```json
{
  "workflow_id": "minimax-h3-ref2v",
  "workflow_version": "1.2.0",
  "price_model": "per_run",
  "amount": 3,
  "currency": "CNY",
  "active": true
}
```

这样改价只改业务应用配置，不需要动工作流包，也不需要重建镜像。

### 5.3 版本与动态更新规则

- **不需要重新发布镜像。** 新增工作流、修改已有工作流，都通过发布/更新工作流包完成；Worker 在运行时按 `workflow_ref` 动态下载并加载，无需重建 GPU 镜像。
- **工作流包版本一旦发布，内容不可变。** 不原地覆盖已发布版本，避免 Worker 缓存不一致和任务不可复现。
- **新增工作流**：新建 `workflow_id` 或新版本目录，登记到业务应用（含 `workflow_ref`/`current_version`/价格规则）后即可使用。
- **修改已有工作流**：发布新版本（如 `1.2.0 -> 1.2.1`），在业务应用里切换“当前发布版本”或做灰度；不覆盖旧版本。
- **旧任务不受影响。** 任务记录绑定 `workflow_id + workflow_version`，已提交任务继续按原版本执行。
- **发布调试后的工作流**：调试通过后通过外部业务 API “发布”；发布动作会登记版本元数据（`workflow_ref`/`sha256`/`models`/`resources`）并生成可供 Worker 拉取的包地址。发布后即可被新任务动态加载，无需发镜像。
- **唯一需要发新镜像的情况**：工作流依赖了镜像里没有的自定义节点/系统库/ComfyUI 基础能力。纯 `workflow.json`、参数、模型清单、资源要求变更不需要发镜像。

---

## 6. 模型怎么动态加载

模型不打进镜像。原因很简单：模型动不动几十 GB，打进镜像会让构建、分发、升级都变得很慢。

### 6.1 模型放哪里

放在对象存储或共享模型盘：

```text
s3://ai-models/minimax-h3/model.safetensors
s3://ai-models/qwen-image-2.1/model.safetensors
```

### 6.2 Worker 怎么拿模型（明确机制）

`models.json` 的作用是**声明**模型需求；真正下载/校验/缓存由 **Worker 内的“模型加载器（Model Loader）程序”** 执行。**ComfyUI 本身不作为本方案的执行面模型下载器**：ComfyUI 负责从本地模型目录读取已就绪模型并执行推理。

> 现状参考：仓库里的 `products/video-minimax-h3-singularity` 已采用同样模式——`entrypoint.sh` 在启动前按 `AUTO_DOWNLOAD_WEIGHTS=1` 调用 `download_weights.sh`（`hf`/`huggingface-cli`）把模型下载到 `/models`，再软链到 ComfyUI models 目录后启动 ComfyUI；`video-vdn-minimax-h3` 也有启动前下载脚本，Diffusers 模式下 `from_pretrained()` 仅作为本地缺失时的 HF 回退。新 Worker 应把这套“先就绪、后执行”的模式产品化，而不是依赖 ComfyUI UI 的缺失模型弹窗下载。

推荐分工（职责清晰，便于缓存和权限控制）：

- **业务应用/调度器**：读取/校验工作流包的 `models.json`，生成本次任务允许的模型清单（含来源、sha256、落盘目标），随内部任务下发给 Worker（或 Worker 按 `workflow_ref` 读取 bundle 内 `models.json`，二选一，全局统一）。
- **Worker 模型加载器（必须有，程序化预取）**：按清单下载、校验、落盘、加锁、复用缓存；模型未就绪前不触发 ComfyUI/推理执行。
- **ComfyUI / 推理引擎**：只读取本地模型目录中的文件；不负责对象存储鉴权、不负责 sha256 决策、不负责任意外网下载。

业务应用下发任务时，模型清单示例：

```json
{
  "models": [
    {
      "name": "minimax-h3",
      "source": "s3",
      "uri": "s3://ai-models/minimax-h3/model.safetensors",
      "sha256": "abc123...",
      "target": "/models/diffusion_models/minimax_h3.safetensors",
      "size_bytes": 11811160064
    }
  ]
}
```

`models.json`/任务模型清单建议字段：

| 字段 | 作用 |
|---|---|
| `name` | 模型逻辑名（日志/排障） |
| `source` | `s3`/`oss`/`http`(预签名)/`hf`(可选白名单) / `local` |
| `uri` / `repo_id` | 对象存储地址、预签名 URL 或受控 HF 仓库 |
| `revision` | HF/版本锁定（使用 HF 源时必填） |
| `sha256` | 完整性校验（生产任务必填） |
| `target` | Worker 本地落盘路径（必须落在允许的模型根目录） |
| `size_bytes` | 可选，用于磁盘预检查/进度 |

Worker 模型加载器执行流程：

1. 校验模型清单：来源白名单、`target` 必须在 `MODEL_CACHE_DIR`/允许目录内、字段完整。
2. 计算缓存键（优先 `sha256`，其次 `source+uri+revision`），命中缓存则直接复用。
3. 未命中则加同键锁，下载到临时文件（支持断点续传/重试）。
4. 校验 `sha256`（及可选 size）；失败则删除临时文件并报错。
5. 原子移动到 `target`，写入缓存索引（最近使用时间、引用计数、来源）。
6. 所有必需模型就绪后，才提交工作流给 ComfyUI 执行。

### 6.3 ComfyUI 内置下载能力的边界（为什么不把它当主方案）

ComfyUI 确实有缺失模型/模板模型下载能力（模板 `properties.models` 元数据、Missing Models 面板、Desktop 下载队列等），但它不满足本方案的执行面要求：

- **触发方式偏交互**：主要面向打开模板/工作流时补齐模型，不适合无头 Worker 按任务自动预取。
- **来源与协议受限**：更偏 HF/Civitai 等 URL 场景；本方案需要支持 `s3/oss/内网对象存储/预签名 URL`。
- **缺少强一致约束**：本方案需要 `sha256`、固定 `target`、缓存键、原子落盘、并发锁、失败可重试。
- **安全边界不够**：Worker 不应按工作流里的任意 URL 自由下载，只能下载业务应用允许的模型。

仓库现状也支持这个判断：`products/video-minimax-h3-singularity` 使用自定义 `download_weights.sh + entrypoint.sh` 在启动前下载并软链模型，不依赖 ComfyUI 缺失模型 UI；`products/video-vdn-minimax-h3` 同样是脚本预取，Diffusers 的 `from_pretrained()` 仅是 HF 生态回退，不是 ComfyUI 机制。

**设计决策：**

| 场景 | 是否使用 | 说明 |
|---|---|---|
| 生产 Worker 执行任务 | **不依赖 ComfyUI 内置下载** | 使用 Worker 模型加载器按 `models.json` 预取 |
| Worker 启动预热/离线准备 | **使用模型加载器/脚本** | 借鉴 H3 `download_weights.sh`，但补齐 sha256/白名单/锁 |
| 桌面调试/人工打开模板 | 可选使用 ComfyUI 内置下载 | 仅调试便利，不进入生产执行链路 |
| Diffusers/HF 专用镜像 | 可作为受控回退 | 仍需受白名单、版本锁和缓存目录约束 |

因此结论是：**ComfyUI 内置下载可作为桌面/调试辅助，不作为生产 Worker 主机制。** 生产执行仍由 Worker 模型加载器统一处理；ComfyUI 只消费本地已就绪模型。

### 6.4 缓存与安全策略

- 热点模型常驻；冷门模型按 LRU/TTL 清理。
- 多任务并发请求同一模型时加锁，避免重复下载和半成品文件。
- 只允许白名单来源（对象存储桶/域名/HF repo）；禁止任意外部 URL。
- `target` 必须在允许目录（默认 `/models`），防止路径穿越。
- 生产任务必须校验 `sha256`；校验失败不得进入执行。
- 下载使用临时文件 + 原子 rename；失败可安全重试。
- 可配置 `HF_ENDPOINT`/镜像，但仅作为受控下载源，不改变“先校验后执行”规则。

一句话：**模型像食材，用的时候从仓库拿，常用就放厨房冰箱里，不直接砌进墙里。** 取食材的是 Worker 模型加载器，不是灶台（ComfyUI）自己去外面采购。

---

## 7. API 怎么分

现在有两类 API，不能混在一起。

### 7.1 用户访问的公开/外部 API

这是业务应用提供的，面向真实用户和外部系统。Worker 只能通过内网访问其中的“Worker 专用”子集（签名鉴权、最小权限），不得拿到用户支付信息。

#### 查工作流

```http
GET /v1/workflows
```

返回：

```json
{
  "workflows": [
    {
      "id": "minimax-h3-ref2v",
      "name": "MiniMax H3 参考图生成视频",
      "description": "上传参考图，生成 5 秒或 10 秒视频",
      "current_version": "1.2.0",
      "price": {
        "amount": 3,
        "currency": "CNY",
        "unit": "per_run"
      }
    }
  ]
}
```

注意：价格来自业务应用，不来自 Worker。

#### 问价

```http
POST /v1/workflows/minimax-h3-ref2v/quote
```

请求：

```json
{
  "workflow_version": "1.2.0",
  "inputs": {
    "prompt": "一只猫走进阳光里",
    "image_url": "https://example.com/cat.png",
    "seconds": 5
  }
}
```

返回：

```json
{
  "quote_id": "q_123",
  "workflow_id": "minimax-h3-ref2v",
  "workflow_version": "1.2.0",
  "amount": 3,
  "currency": "CNY",
  "expires_at": "2026-12-15T12:10:00Z"
}
```

#### 提交任务

```http
POST /v1/runs
```

请求：

```json
{
  "workflow_id": "minimax-h3-ref2v",
  "workflow_version": "1.2.0",
  "quote_id": "q_123",
  "inputs": {
    "prompt": "一只猫走进阳光里",
    "image_url": "https://example.com/cat.png",
    "seconds": 5,
    "seed": 123456
  },
  "payment_token": "pay_auth_xxx",
  "idempotency_key": "order-20261215-0001"
}
```

返回：

```json
{
  "run_id": "run_abc123",
  "status": "authorized",
  "status_url": "/v1/runs/run_abc123"
}
```

#### 查结果

```http
GET /v1/runs/run_abc123
```

返回：

```json
{
  "run_id": "run_abc123",
  "workflow_id": "minimax-h3-ref2v",
  "status": "succeeded",
  "result": {
    "video_url": "https://api.example.com/v1/files/run_abc123?sign=xxx"
  },
  "billing": {
    "amount": 3,
    "currency": "CNY",
    "status": "captured"
  }
}
```

用户永远只访问这一套 API。

#### 发布调试后的工作流（外部管理 API）

供后台/CI 在工作流调试通过后调用（管理员鉴权）：

```http
POST /v1/admin/workflows/{workflow_id}/versions
```

请求示例：

```json
{
  "version": "1.2.1",
  "bundle_url": "s3://workflow-bundles/minimax-h3-ref2v/1.2.1.tar.gz",
  "sha256": "def456...",
  "activate": true
}
```

返回：版本元数据（含 `workflow_ref`、`sha256`、`resources`、`models` 摘要）。发布后业务应用可立即把该版本下发给 Worker；Worker 按 `workflow_ref` 动态下载到本地缓存目录并加载，不需要重新发布镜像。

#### Worker 拉取工作流包（外部 API，Worker 可访问）

Worker 按业务应用下发的 `workflow_ref` 获取包；推荐“预签名 URL 直下对象存储”，业务应用只负责签发短时效下载地址。若需要走业务 API 中转，可提供：

```http
GET /v1/internal/workflow-bundles/{workflow_id}/{version}
Authorization: Bearer <worker-signed-token>
```

返回：302 到预签名下载 URL，或流式返回 bundle。Worker 将包下载到本地缓存目录（如 `/var/lib/worker/bundles/{workflow_id}/{version}/`），校验 `sha256` 后解压/加载；命中缓存则跳过下载。

发布后的典型流程：外部 API 发布版本 -> 业务应用下发任务/同步指令 -> Worker 调用外部 API 获取 bundle 元数据或下载地址 -> 下载到指定目录 -> 校验并激活本地缓存。

### 7.2 Worker 的内部 API

这是业务应用调用 Worker 的接口，不对外网开放。Worker 内部也会作为客户端访问外部业务 API（仅限工作流包/模型元数据下载相关接口）。

#### 触发工作流同步（可选，镜像内 API）

用于“已发布但想提前预热/手动同步”场景；正常情况下执行任务时也会按 `workflow_ref` 自动拉取。

```http
POST /internal/workflows/sync
```

请求：

```json
{
  "workflow_id": "minimax-h3-ref2v",
  "version": "1.2.1",
  "workflow_ref": "s3://workflow-bundles/minimax-h3-ref2v/1.2.1.tar.gz",
  "sha256": "def456..."
}
```

行为：Worker 调用外部业务 API/预签名地址下载 bundle 到指定缓存目录（默认 `/var/lib/worker/bundles/{workflow_id}/{version}/`，可由 `WORKFLOW_BUNDLE_CACHE_DIR` 配置），校验 sha256，解压并标记为可用；返回本地路径与缓存状态。

#### 创建内部任务

```http
POST /internal/jobs
```

请求：

```json
{
  "job_id": "job_123",
  "workflow_ref": "s3://workflow-bundles/minimax-h3-ref2v/1.2.0.tar.gz",
  "workflow_sha256": "def456...",
  "inputs": {
    "prompt": "一只猫走进阳光里",
    "image_url": "https://example.com/cat.png",
    "seconds": 5,
    "seed": 123456
  },
  "models": [
    {
      "name": "minimax-h3",
      "uri": "s3://ai-models/minimax-h3/model.safetensors",
      "sha256": "abc123...",
      "target": "/models/minimax-h3/model.safetensors"
    }
  ],
  "output": {
    "upload_url": "https://storage.example.com/upload/job_123?sign=xxx",
    "result_path": "outputs/job_123/video.mp4"
  },
  "resource_limits": {
    "timeout_seconds": 900,
    "max_concurrency": 1
  },
  "callback_url": "https://billing.internal/callbacks/job_123",
  "token": "signed-jwt-token"
}
```

注意这个请求里**没有**：

- `amount`
- `currency`
- `quote_id`
- `payment_token`
- `user_id`
- `idempotency_key`

Worker 不需要知道这些。

#### Worker 回调状态

跑完后，Worker 调业务应用：

```http
POST /internal/callbacks/job_123
```

```json
{
  "job_id": "job_123",
  "status": "succeeded",
  "output": {
    "path": "outputs/job_123/video.mp4"
  },
  "started_at": "2026-12-15T11:55:00Z",
  "finished_at": "2026-12-15T11:57:30Z"
}
```

如果失败：

```json
{
  "job_id": "job_123",
  "status": "failed",
  "error": {
    "code": "OOM",
    "message": "CUDA out of memory"
  },
  "finished_at": "2026-12-15T11:56:10Z"
}
```

业务应用收到失败后，负责退款。Worker 不管。

---

## 8. 完整调用链路

```text
1. 用户调用业务应用：查工作流
2. 业务应用返回工作流列表和价格

3. 用户调用业务应用：问价
4. 业务应用检查参数，生成报价单

5. 用户支付授权 / 冻结余额
6. 业务应用保存订单，禁止重复提交

7. 业务应用选择一个 Worker
8. 业务应用给 Worker 发签名任务：
   - 工作流包地址
   - 模型清单
   - 用户参数
   - 输出位置
   - 超时限制

9. Worker 下载/加载工作流包（按 `workflow_ref` 从对象存储或外部 API 预签名地址下载到本地缓存目录 `/var/lib/worker/bundles/...`，校验 sha256，命中缓存则复用）
10. Worker 下载/加载缺失模型（模型加载器执行）
11. Worker 调用 ComfyUI 执行
12. Worker 上传结果
13. Worker 回调业务应用：成功或失败

14. 业务应用：
   - 成功：真正扣款，生成账单
   - 失败/超时：释放授权或退款

15. 用户查询业务应用，拿到结果和账单
```

人话版：

> 用户在前台点单付钱，前台把小票递给厨房；厨房只按小票做菜，做完告诉前台；前台再决定扣钱还是退钱。

---

## 9. 计费应用负责什么

计费应用是独立的普通后端服务，不跑 GPU。

它至少包括这些模块：

| 模块 | 负责什么 |
|---|---|
| 用户与鉴权 | API Key、登录、租户隔离 |
| 工作流目录 | 展示/发布有哪些工作流、哪些版本可用；提供 Worker 可访问的 bundle 下载地址 |
| 定价模块 | 每个版本多少钱、按什么规则收费 |
| 报价模块 | 生成短期有效的 quote |
| 支付模块 | 钱包、预授权、扣款、退款 |
| 订单模块 | 防重复提交、订单状态 |
| 调度模块 | 根据显存/GPU 要求选 Worker |
| 任务状态 | 聚合 Worker 回调，给用户看进度 |
| 账单模块 | 消费记录、对账、发票 |
| 管理后台 | 上架工作流、改价、下架、查数据 |

### 重要边界

这些事情只能在计费应用里做：

- 决定价格
- 决定用户能不能用
- 决定扣多少钱
- 决定退款不退款
- 决定工作流是否上架
- 生成用户可见的结果链接

这些事情只能在 Worker 里做：

- 加载工作流
- 加载模型
- 跑 ComfyUI
- 上传结果
- 汇报状态

---

## 10. 调度怎么做

业务应用下发任务前，要看工作流需要什么资源。

`resources.json` 示例：

```json
{
  "min_gpu_vram_gb": 48,
  "preferred_gpu": "H100",
  "timeout_seconds": 900,
  "max_concurrency": 1
}
```

调度流程：

1. 用户任务通过计费检查。
2. 业务应用读取工作流版本的 `resources.json`。
3. 找一台空闲且显存够的 Worker。
4. 把任务发给它。
5. 没有合适 Worker 就排队。

用户不关心跑到哪台机器，也不关心是 4090、A100 还是 H100。

---

## 11. 任务状态怎么流转

计费应用里的任务状态：

```text
quoted       已问价
   |
authorized   已授权/冻结余额
   |
dispatching  正在派发给 Worker
   |
queued       Worker 已收到，正在排队
   |
running      正在执行
   |
succeeded    执行成功
   |       \
   |        -> captured    已扣款
failed / canceled / timeout
   |
refunded / released
```

Worker 内部只需要自己的执行状态：

```text
received -> loading -> running -> uploading -> completed
                                  |
                                failed
```

两套状态不要混在一起：

- 计费应用记录“钱和订单状态”。
- Worker 记录“任务执行状态”。

---

## 12. 数据放在哪里

### 计费应用数据库

| 表 | 作用 |
|---|---|
| `workflows` | 工作流基础信息 |
| `workflow_versions` | 版本、bundle 地址、schema、资源要求 |
| `price_rules` | 每个版本的价格规则 |
| `quotes` | 报价单 |
| `orders` | 订单、幂等键 |
| `payments` | 授权、扣款、退款记录 |
| `runs` | 用户任务状态 |
| `ledger` | 账单流水 |
| `audit_logs` | 操作审计 |

### Worker 本地状态

Worker 不存长期业务数据，只存临时状态：

| 状态 | 作用 |
|---|---|
| `active_jobs` | 当前正在跑的任务 |
| `loaded_bundles` | 已缓存的工作流包（默认 `/var/lib/worker/bundles/{workflow_id}/{version}/`，可配置 `WORKFLOW_BUNDLE_CACHE_DIR`） |
| `model_cache` | 已缓存的模型 |
| `task_logs` | 临时运行日志 |

Worker 通过外部业务 API（`WORKFLOW_API_BASE_URL` + Worker 签名 token）获取已发布工作流的元数据/下载地址；下载目标为上述指定缓存目录。

Worker 重启后，可以从业务应用重新拉取任务状态或由调度器重派。

### 对象存储

| 目录 | 内容 |
|---|---|
| `workflow-bundles/` | 工作流包 |
| `models/` | 模型权重 |
| `outputs/` | 生成结果 |
| `inputs/` | 用户上传图片/视频 |

---

## 13. 后台管理怎么改价和上架

管理员后台属于计费应用，不属于 Worker。

### 上架工作流

```text
上传 / 调试 bundle
  -> 校验 schema / models / resources
  -> 试跑一次
  -> 通过外部管理 API 发布版本（登记 workflow_ref/sha256/models/resources）
  -> 设置价格规则
  -> 激活当前版本（activate）
```

发布后，Worker 可通过外部 API 获取该版本下载地址，并动态下载到指定缓存目录；无需重建镜像。

### 改价

直接在后台改 `price_rules`：

- 新价格只对发布后的新订单生效。
- 已经创建的报价单不受影响。
- 已经排队或正在跑的任务按旧价格结算。

### 下架工作流

- 新订单不能提交。
- 已下单任务继续执行。
- 历史账单保留。

---

## 14. 安全设计

### 14.1 Worker 不能被随便调用

Worker 的内网接口必须保护：

- 不暴露公网。
- 使用 mTLS 或内网服务身份认证。
- 每个任务带签名 token。
- 只能使用后台发布过的工作流。
- 只能使用业务应用允许的模型清单（`models.json`/任务下发清单）；模型下载由 Worker 模型加载器执行，不依赖 ComfyUI UI 手工下载。
- 只能从业务应用签发的 `workflow_ref`/预签名地址下载工作流包到指定缓存目录，不能自己去抓任意外部 URL。
- 只能从白名单模型源（对象存储/预签名 URL/受控 HF 仓库）下载模型；必须校验 sha256，落盘路径必须在允许目录。
- Worker 访问外部业务 API 时使用独立的 Worker 身份/短时效签名 token，只能读 bundle 元数据/下载地址，不能访问用户、订单、支付接口。
- token 里写清楚 `job_id`、工作流版本、过期时间。
- Worker 校验签名后才执行。

token 里不放金额，也不放用户隐私。

### 14.2 工作流包和模型要校验

- bundle 下载后校验 sha256。
- 模型下载后校验 sha256。
- 校验失败直接任务失败，不执行。

### 14.3 支付密钥不进镜像

镜像里绝对不要有：

- 支付宝/微信/Stripe 私钥
- 数据库账号
- 对象存储长期密钥
- 用户余额信息

Worker 上传结果可以用业务应用签发的临时上传 URL。

### 14.4 不让用户上传任意工作流

用户不能直接传 workflow JSON 给 Worker 执行。

只能从后台发布过的工作流里选。否则会有两个风险：

1. 任意代码执行风险。
2. 计费规则无法对应。

---

## 15. 和当前仓库怎么接

### 15.1 新增目录建议

```text
products/workflow-worker/          # 执行镜像
  Dockerfile
  entrypoint.sh
  worker-api/
  workflow-loader/
  model-loader/
  README.md

apps/billing-api/                  # 独立计费/业务应用
  README.md
  api/
  billing/
  scheduler/
  admin/

docs/
  dynamic-workflow-product-plan.md # 本文档

workflows/                         # 示例工作流包
  minimax-h3-ref2v/1.0.0/
  minimax-h3-t2v/1.0.0/
```

### 15.2 `catalog.yaml` 里只登记执行镜像

```yaml
- name: workflow-worker
  path: products/workflow-worker
  tag: v0.49.0
  image: ghcr.io/gpurun/product/workflow-worker:v0.49.0
  description: Dynamic workflow execution worker with model loader
  framework: ComfyUI
  version: 0.49.0
  port: 8080
  depends_on:
    - comfyui
```

计费应用不是 GPU 镜像，不需要放进 `catalog.yaml` 的 GPU 产品目录。

### 15.3 老产品迁移

不要立刻删除：

- `products/video-minimax-h3-singularity`
- `products/image-qwen-image-21-comfyui-*`

建议分两步：

1. 先把它们的工作流迁成 bundle。
2. 把现有 `download_weights.sh`/启动前预取逻辑抽象为 Worker 模型加载器能力（保留“先下载到本地目录、再启动推理”的机制；补齐来源白名单、sha256、锁、缓存索引）。
3. 再让计费应用统一调度到 `workflow-worker`。

老镜像保留一段时间，给老客户平滑迁移。

---

## 16. 落地步骤

### 第一阶段：把执行镜像做干净

目标：**镜像只执行任务，不碰钱。**

要做：

1. 新建 `products/workflow-worker`。
2. 从镜像里移除所有价格、支付、订单相关代码。
3. 实现工作流加载器：按 `workflow_ref` 下载并缓存 bundle；支持调用外部业务 API 获取已发布工作流包/预签名地址，并动态下载到指定缓存目录（`WORKFLOW_BUNDLE_CACHE_DIR`）。
4. 实现模型加载器程序（Worker 启动前/任务执行前程序化预取，不依赖 ComfyUI 缺失模型 UI 下载）：读取任务中的模型清单（或 bundle 内 `models.json`），按白名单来源下载到临时文件、校验 sha256、原子落盘到 `MODEL_CACHE_DIR`、加锁去重、记录缓存索引；全部就绪后再调用 ComfyUI。
5. 实现内部任务 API：
   - `POST /internal/jobs`
   - `GET /internal/jobs/{job_id}`
   - `POST /internal/jobs/{job_id}/cancel`
   - `POST /internal/workflows/sync`（可选：触发从外部 API 同步已发布工作流到指定目录）
6. Worker 只接受签名任务；访问外部业务 API/对象存储使用独立 Worker 凭证；ComfyUI 仅使用本地已准备好的模型目录。

验收：

- 镜像里搜不到 `payment`、`price`、`amount`、`refund` 等业务词。
- 修改价格不需要重建镜像。
- 新增/修改工作流不改镜像，只发新 bundle/新版本并在业务应用切换。

### 第二阶段：做独立计费应用

目标：**用户只访问一个业务 API。**

要做：

1. 实现工作流目录和版本管理。
2. 实现“发布调试后工作流”外部管理 API（登记版本、bundle 地址、sha256、激活状态）。
3. 实现价格规则和报价单。
4. 实现钱包/支付授权/扣款/退款。
5. 实现订单幂等。
6. 实现调度器，把签名任务发给 Worker。
7. 实现用户任务状态查询。
8. 实现结果链接签名。
9. 实现 Worker 可访问的工作流包获取接口（预签名 URL/受控下载），仅暴露已发布版本。

验收：

- 用户只调用业务应用 API。
- 失败任务自动退款。
- 重复 `idempotency_key` 不重复扣款。
- 价格改动只影响新订单。

### 第三阶段：迁移 H3 工作流

要做：

1. 把 `minimax-h3-ref2v` 做成 bundle。
2. 把 `minimax-h3-t2v` 做成 bundle。
3. 在计费应用里配置价格。
4. 跑通端到端：用户下单 -> Worker 执行 -> 扣款 -> 返回视频。
5. 对比老镜像输出，确认效果一致。

### 第四阶段：商业化增强

1. 管理后台。
2. 消费记录和对账。
3. 优惠券和套餐。
4. 多 Worker 调度。
5. 成功率、排队时长、成本监控。
6. 多引擎支持：VDN、Diffusers、LLM。

---

## 17. 验收标准

这套方案做完后，必须满足：

1. **用户只访问业务应用的一套 API。**
2. **GPU 镜像不对外暴露。**
3. **镜像里没有计费、支付、价格代码。**
4. **改价格不需要改镜像，也不需要改工作流包。**
5. **新增/修改工作流不需要重建镜像；发布调试后的工作流通过外部 API 完成登记，Worker 可访问外部 API/预签名地址并动态下载到指定目录后生效。**
6. **模型不打进镜像，按需下载并缓存。**
7. **Worker 只执行签名任务。**
8. **成功由业务应用扣款，失败由业务应用退款。**
9. **用户可以用 `run_id` 查到任务状态和结果。**
10. **所有任务都能追踪到工作流版本、模型版本和执行日志。**

---

## 18. 常见坑和规避办法

| 坑 | 后果 | 规避办法 |
|---|---|---|
| Worker 直接暴露公网 | 任何人都能白嫖 GPU | 只内网访问 + 签名 token |
| token 里带金额 | Worker 又变成计费系统 | token 只带执行信息 |
| 价格放工作流包 | 改价要重新发包 | 价格放计费应用 |
| 模型打进镜像 | 镜像巨大、升级慢 | 对象存储 + 本地缓存 |
| 模型不校验 hash | 用错模型，结果异常 | 下载后校验 sha256 |
| 回调失败 | 任务成功但状态卡住 | 回调重试 + 业务应用主动轮询 |
| 原地修改已发布工作流版本 | 同样输入结果不一致、缓存脏读 | 发布后版本不可变；修改走新版本 |
| 用户重复提交 | 重复扣款 | 订单幂等键 |
| 调度不看显存 | OOM 频发 | `resources.json` + GPU 路由 |
| 结果永久保存 | 存储成本失控 | 签名 URL + 过期清理 |

---

## 19. 最终用户视角

用户看到的是非常简单的一套流程：

1. 打开工作流列表。
2. 看到说明和价格。
3. 选一个工作流，填参数。
4. 问价。
5. 支付或冻结余额。
6. 提交任务，拿到 `run_id`。
7. 查进度。
8. 成功后拿到结果链接。
9. 失败自动退款。

用户完全不需要知道：

- 用的是哪个镜像。
- 哪台 GPU 在跑。
- 工作流包在哪里。
- 模型怎么缓存。
- Worker 如何回调。

这才是我们要的产品体验：

> **业务应用负责把 AI 包装成商品，执行镜像只负责把商品生产出来。**
