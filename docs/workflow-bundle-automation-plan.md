# 工作流 Bundle 自动化方案（最少用户操作）

> 目标：用户在 ComfyUI 里把工作流调通后，**只做 1 次“打包/发布”动作**，就能生成可复用 bundle；后续复用只传 `workflow_id + version + params`，不再手工抄 JSON、绑节点、写 index。

## 1. 现状与问题

当前可复用单位是 `workflow-worker` 的 bundle 目录（`products/workflow-worker/workflow-bundles/<slug>/<version>/`），包含：

- `workflow.json`（ComfyUI API 格式，执行用）
- `params.json`（用户参数 -> 节点输入绑定，复用关键）
- `schema.json`（对外参数说明）
- `models.json`（模型清单/来源/sha256）
- `resources.json` / `custom_nodes.txt` / `bundle.json` / `README.md`
- `workflow-bundles/index.json`（本地索引，`workflow_id -> slug/version/path`）

问题：这些文件如果手工维护，用户要重复做导出、找节点 id、写绑定、写模型、改 index，容易漏且不可复用。

## 2. 产品方案（开发一次，打包一次，到处复用）

### 角色分工（不变）

- **OpenChamber + ComfyUI 开发镜像**：开发/调试工作流（改提示词、连线、节点、跑通）。
- **workflow-worker 执行镜像**：加载 bundle、补模型、绑定 params、执行、上传、回调。**不含价格/支付**。
- **业务/计费应用（apps/gpus）**：用户、价格、支付、订单、调度；只把 `workflow_id/version/params` 发给 worker。

### 自动化主链路

```text
ComfyUI 调通 workflow
   |
   | (1) 导出 API workflow.json（一次）
   v
Bundle Packager（自动）
   |-- 生成 workflow.json / bundle.json / resources.json / README.md
   |-- 自动推断 params.json 绑定（prompt/seed/steps/size/sampler/...）
   |-- 自动生成 schema.json（默认值来自 workflow）
   |-- 自动扫描 models.json（从 loader 节点提取模型名）
   |-- 自动生成 custom_nodes.txt/class_types
   |-- 自动更新 index.json
   v
bundle 目录（可直接被 worker 本地加载）
   |
   | (可选, 发布) 上传/登记到 apps/gpus bundle 仓库
   v
复用：POST /v1/runs 只传 workflow_id + version + params
```

### 自动化边界（哪些全自动，哪些只需确认一次）

自动完成（无需手工写文件）：
- bundle 目录结构与全部样板文件生成
- `params.json` 绑定推断（按常见输入名：text/seed/steps/cfg/width/height/sampler/scheduler/denoise/filename_prefix 等）
- `schema.json` 默认值/类型推断
- `models.json` 模型名自动提取
- `index.json` 自动新增/更新
- worker 侧复用执行（已有）：按 bundle + params 运行，模型按 `MODEL_SOURCE_ORDER=hf,modelscope,oss` 获取

仍需人工确认一次（自动化无法可靠猜对）：
- `models.json` 的 `target` 目录（如 `diffusion_models/` vs `checkpoints/`）与 `sources/sha256`（生产必填）
- 暴露给用户的 params 白名单（避免把内部调试字段暴露出去）
- 非标准节点/特殊业务语义（例如某个 text 字段不是 prompt）

> 这一步确认是“打包时一次”，不是每次运行都做。

## 3. 本次落地的自动化能力（代码）

### 3.1 一句话构建/发布（推荐，带确认闸门）

新增：`products/workflow-worker/tools/release_workflow.py`（底层复用 `worker/workflow/bundler.py`）。

**Plan（先给确认事项，不落盘）：**
```bash
python products/workflow-worker/tools/release_workflow.py \
  --workflow-json ./myflow.api.json \
  --workflow-id my-flow --version 1.0.0 \
  --output-root ./workflow-bundles
```
输出 PLAN：暴露参数、模型 target/source/sha256、是否覆盖版本、自定义节点、发布目标（index 路径）；有待确认项（review/warning）时退出码 `2`，无确认项时退出码 `0`。`--apply-if-clear` 仅在无确认项时自动构建+发布。

**Apply（用户确认后执行，构建+发布）：**
```bash
python products/workflow-worker/tools/release_workflow.py \
  --workflow-json ./myflow.api.json \
  --workflow-id my-flow --version 1.0.0 \
  --output-root ./workflow-bundles \
  --yes
```
`--yes` 后才生成 bundle 并更新 `index.json`（本地发布）；worker 配置 `WORKFLOW_BUNDLE_LOCAL_DIR` 指向该 root 即可复用。

可选参数：`--expose-param`、`--custom-node`、`--model-overrides`（JSON，补齐 target/sources/sha256）。

### 3.2 低层一键打包 CLI（无确认报告）

新增：`products/workflow-worker/tools/package_bundle.py`  
核心逻辑：`products/workflow-worker/worker/workflow/bundler.py`

```bash
python products/workflow-worker/tools/package_bundle.py \
  --workflow-json ./myflow.api.json \
  --workflow-id my-flow \
  --version 1.0.0 \
  --output-root ./workflow-bundles \
  --title "My Flow" \
  --category image \
  --gpu "24GB+"
```

输出：生成 `workflow-bundles/my-flow/1.0.0/*` 并更新 `workflow-bundles/index.json`。

### 3.2 Worker 内部打包接口（给 OpenChamber/CI 调用）

新增：`POST /internal/workflows/package`（仅内部使用）

- 请求：`workflow_id/version/slug/title/... + workflow(API JSON)`
- 行为：在 `WORKFLOW_BUNDLE_LOCAL_DIR` 下生成 bundle 并更新 `index.json`
- 返回：`bundle_dir/index_path/files`
- 约束：沿用 worker 现有“无计费字段”边界（不接受价格/支付字段）

相关代码：
- `products/workflow-worker/worker/api/schemas.py`：`WorkflowPackageRequest/Response`
- `products/workflow-worker/worker/api/app.py`：`/internal/workflows/package`
- `products/workflow-worker/worker/workflow/bundler.py`：打包实现

### 3.3 OpenChamber skill 引导（减少手工）

更新：`products/workflow-worker-openchamber-dev/skills/comfyui-workflow/SKILL.md`
- 增加“Package as reusable bundle (one command)”章节，代理可直接按该命令打包。

## 4. 用户最简操作步骤

### 方案 A（最简，本地/单环境）

1. 在 OpenChamber 打开 ComfyUI（`127.0.0.1:8188`），调好工作流并**导出 API 格式** `myflow.api.json`（只做一次导出）。
2. 运行 1 条打包命令（上面的 `package_bundle.py`），自动生成 bundle + 更新 index。
3. （仅首次/模型未知时）补一次 `models.json` 的 `sources/sha256/target`；之后复用不再改。

完成后复用（无需再进 ComfyUI）：用户从业务页面（`apps/web` / `apps/api`）提交一次运行请求，
`apps/gpus` 将其放入对应组织的 `queued` 队列；worker 主动 claim 后执行并回报。
worker 运行时不暴露 `POST /internal/jobs`（已下线），gpurun 也不主动调 worker。

业务侧提交的是 `workflow_id/version/params`，状态与计费全部由 `apps/gpus` 维护；
worker 只拿到鉴权后的 job（含 bundle/模型下载地址、结果上传 URL、callback/heartbeat URL），
不知道价格/用户/支付信息。详见 `docs/gpurun/gpurun-worker-api-spec.md`。

### 方案 B（平台化，面向最终用户“1 次发布”）

1. 用户在 ComfyUI 调通后点击“发布工作流”（前端按钮）。
2. 平台自动：导出 API JSON -> 调 `POST /internal/workflows/package`（或 CI 打包）-> 校验 -> 上传 bundle -> 登记 `workflow_id/version`。
3. 用户后续在业务页面只选工作流并填参数运行；计费/鉴权由 apps/gpus 处理。

用户侧感知只有 **“发布”一次**。

## 5. 验收标准

- 给定一个 API workflow JSON，执行 1 条命令即可生成完整 bundle 目录且 `index.json` 被更新。
- worker 配置 `WORKFLOW_BUNDLE_LOCAL_DIR` 后可直接按 `workflow_id/version` 发现该 bundle。
- 仅修改 `params` 即可复用运行同一 workflow（无需改 workflow JSON）。
- bundle/worker 接口不包含任何价格/支付字段。

## 6. 后续迭代（进一步减少操作）

- OpenChamber UI 增加“导出并打包”按钮（直接调用 `/internal/workflows/package`）。
- 打包时自动比对 `/object_info`：校验 class_type、自动识别 custom_nodes。
- 打包时自动对接模型仓库元数据：补全 `target/sources/sha256`（命中已知模型映射）。
- 发布流水线：打包 -> smoke test -> 上传 OSS/模型仓库登记 -> apps/gpus 上架版本（灰度）。
