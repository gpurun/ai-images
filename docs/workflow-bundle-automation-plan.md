# 工作流 Bundle 自动化方案（最少用户操作）

> 目标：用户在 ComfyUI 里把工作流调通后，**只做 1 次“打包/发布”动作**，就能生成可复用 bundle；后续复用只传 `workflow_id + version + params`，不再手工抄 JSON、绑节点、写 index。

## 1. 现状与问题

当前可复用单位是 `workflow-worker` 的 bundle 目录（`products/workflow-worker/workflow-bundles/<slug>/<version>/`），包含：

- `workflow.json`（ComfyUI API 格式，执行用）
- `params.json`（用户参数 -> 节点输入绑定，复用关键）
- `schema.json`（对外参数说明）
- `models.json`（模型清单/来源/sha256）
- `resources.json` / `custom_nodes.json` / `bundle.json` / `README.md`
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
   |-- 自动生成 custom_nodes.json（结构化）并识别 class_types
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
- bundle 目录结构与全部样板文件生成（含 `custom_nodes.json` schema）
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

### 方案 A（CLI/skills，当前推荐落地）

**用户操作（1 次发布）**
1. 在 ComfyUI 调通工作流，导出 API 格式 `myflow.api.json`（ComfyUI 原生导出，无需二开）。
2. 执行 plan（只检查，不落盘）：
   ```bash
   python products/workflow-worker/tools/release_workflow.py      --workflow-json ./myflow.api.json      --workflow-id my-flow --version 1.0.0      --output-root ./workflow-bundles
   ```
3. 若有确认项（缺 sha256/source、custom_nodes unconfirmed/verify、覆盖版本），补齐后再 apply：
   ```bash
   python products/workflow-worker/tools/release_workflow.py ... --yes
   ```
4. 上传并登记到 gpurun（现有工具）：
   ```bash
   python products/workflow-worker/tools/register_bundle.py      --base-url https://<gpurun> --token <WORKFLOW_WORKER_CREDENTIAL>      --workflow-id my-flow --version 1.0.0      --bundle-root products/workflow-worker/workflow-bundles/my-flow/1.0.0      --publish
   ```
5. 在 gpurun 控制台确认版本 active/latest 并配置价格规则；之后业务侧只传 `workflow_id/version/params`。

**需要配置**
- gpurun：对象存储（upload-url）、`WORKFLOW_WORKER_CREDENTIAL`（register/publish）、价格规则。
- worker：`GPURUN_BASE_URL` + `WORKFLOW_WORKER_TOKEN` + `WORKFLOW_JOB_HMAC_SECRET`；gated HF 模型需 `HF_TOKEN` 或 OSS 镜像源。
- 发布机：可访问 gpurun；Python 可运行 tools。

**建议补齐（开发）**
- 提供单条 `publish` 封装（plan->confirm->package->upload->register->publish），供 CLI/skill 调用。
- 发布校验强制：`models[].sha256/size_bytes/sources/target` 必填；`custom_nodes.json` 不得含 `TODO/unconfirmed/verify`；`models=[]` 仅允许明确无模型的 workflow。

### 方案 B（平台化，面向最终用户“1 次发布”，后续）

1. 用户在 OpenChamber/控制台点击“发布工作流”（不改 ComfyUI 核心；ComfyUI 仅导出 API JSON）。
2. 平台自动：导出/读取 API JSON -> plan 校验 -> `POST /internal/workflows/package`（或 CI 打包）-> 上传 bundle -> 登记/发布 workflow_id/version。
3. 用户后续在业务页面只选工作流并填参数运行；计费/鉴权由 apps/gpus 处理。

> OpenChamber 面板按钮/表单暂不实现；当前优先 CLI/skills + gpurun 现有控制台。

## 5. 验收标准

- 给定一个 API workflow JSON，执行 1 条命令即可生成完整 bundle 目录且 `index.json` 被更新。
- worker 配置 `WORKFLOW_BUNDLE_LOCAL_DIR` 后可直接按 `workflow_id/version` 发现该 bundle。
- 仅修改 `params` 即可复用运行同一 workflow（无需改 workflow JSON）。
- bundle/worker 接口不包含任何价格/支付字段。
- `custom_nodes.json` 为合法 JSON，包含 `schema_version/workflow_id/version/custom_nodes[]`。

## 6. 现有 bundle 生产就绪审查（2026-12-21）

审查对象：`products/workflow-worker/workflow-bundles/index.json`（16 个 bundle，均 `1.0.0`）。

| 类别 | bundle | 结论 | 原因（人话） |
|---|---|---|---|
| A 可上生产（需配模型源可达） | `minimax-h3-ref-to-video`、`minimax-h3-first-last-frame`、`minimax-h3-lipsync`、`video-upscale-4x` | **可发布（有条件）** | workflow/params/schema/resources/bindings 完整；模型有 sha256 + HF/ModelScope 源；`video-upscale-4x` 模型完整但 workflow 绑定项较少，属于最小可跑；H3 节点依赖需镜像内已安装。 |
| B 已补模型（可发布，有条件） | `qwen-image-txt2img`、`qwen-image-edit-2511-validate`、`flux2-klein-9b-txt2img`、`flux2-klein-9b-face-lock`、`flux2-klein-9b-txt2img-legacy`、`flux2-klein-9b-face-lock-legacy`、`face-match-video-qc`、`multi-face-match-qc` | **可发布（有条件）** | 已补齐 sha256+size_bytes+公开源（HF/ModelScope/GitHub raw）。注意：`flux-2-klein-9b-fp8.safetensors` 所在 HF repo 为 gated（需接受 license/HF_TOKEN），生产建议镜像预置或 OSS/ModelScope 镜像；InsightFace/OpenCV 模型已 pin 公共源。仍需目标镜像 smoke。 |
| C 已定策略（待 smoke） | `qwen3-tts-custom-voice`、`shot-check-qc`、`sharpness-qc`、`paste-face-validate` | **待 smoke 后可发布** | 已确认：`shot-check-qc/sharpness-qc/paste-face-validate` 为无模型文件 workflow，允许 `models=[]` 放行生产（仍需 smoke）。`qwen3-tts-custom-voice` 已改为 C2：显式 ModelScope 模型清单（含 sha256/size_bytes/target），不依赖运行时自动下载。 |

生产发布门槛（必须同时满足）：

1. `models.json` 每个模型都有可达 source + `sha256`（生产必填）+ 正确 `target`。
2. `custom_nodes.json` 无 `TODO/unconfirmed` 项，且镜像已内置对应节点。
3. 在目标镜像做一次真实 ComfyUI smoke（最小参数）并记录结果。
4. 通过 gpurun register/publish 后再对外可见；禁止手工改线上容器。

结论：**当前 12 个 bundle 可进入“有条件可发布”状态（A 类 + B 类已补齐模型）；剩余 4 个（C 类：TTS/QC 运行时下载模型或节点待确认）保留为开发/待补齐资产，不建议直接上线生产。**

## 6. 后续迭代（进一步减少操作）

- OpenChamber UI 增加“导出并打包”按钮（直接调用 `/internal/workflows/package`）。
- 打包时自动比对 `/object_info`：校验 class_type、自动识别 custom_nodes。
- 打包时自动对接模型仓库元数据：补全 `target/sources/sha256`（命中已知模型映射）。
- 发布流水线：打包 -> smoke test -> 上传 OSS/模型仓库登记 -> apps/gpus 上架版本（灰度）。
