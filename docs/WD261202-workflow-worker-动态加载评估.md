# WD261202 workflow-worker 动态加载评估（实施回写）

> 状态：**评估完成，部分落地**（2026-12-21 回写）。
> 结论：WD261202 的“固定镜像 + 动态 workflow bundle/模型”路线可行；仓库已落地 WD worker 镜像、bundle 转换工具和 16 个 bundle。未完成项主要是模型 sha256/来源补齐与真实 ComfyUI 兼容性 smoke。

## 1. 已落地

- 通用执行镜像：`products/workflow-worker/`（v2 worker-active：claim/heartbeat/callback，按 bundle 执行）。
- WD 定制镜像：`products/workflow-worker-wd261202/`（基于 `engine/comfyui:v0.49.0-torch2.8`，内置 WD custom_nodes + `workflow-bundles/`）。
- 开发镜像 MVP：`products/workflow-worker-openchamber-dev/`（OpenChamber + ComfyUI + worker，s6 启动）。
- Bundle 资产：`products/workflow-worker/workflow-bundles/index.json` 共 16 个（H3/Qwen/Flux2/QC/TTS/放大）。
- 工具链：`tools/package_bundle.py`、`tools/release_workflow.py`、`tools/register_bundle.py`、`tools/build_wd261202_bundles.py`。
- bundle 格式：已统一为 `custom_nodes.json`（机器可读 schema），不再使用 `custom_nodes.txt`。

## 2. Bundle 生产就绪结论（与自动化方案一致）

| 状态 | bundle | 说明 |
|---|---|---|
| 可发布（有条件） | `minimax-h3-ref-to-video`, `minimax-h3-first-last-frame`, `minimax-h3-lipsync`, `video-upscale-4x` | 模型有 sha256+HF/ModelScope 源，结构完整；仍需目标镜像 smoke。 |
| 可发布（有条件，模型已补齐） | `qwen-image-txt2img`, `qwen-image-edit-2511-validate`, `flux2-klein-9b-txt2img`, `flux2-klein-9b-face-lock`, `flux2-klein-9b-txt2img-legacy`, `flux2-klein-9b-face-lock-legacy`, `face-match-video-qc`, `multi-face-match-qc` | 已补齐 sha256+size+源；`FLUX.2-klein-9b-fp8` HF repo 为 gated（需 license/HF_TOKEN 或 OSS/ModelScope 镜像）；仍需目标镜像 smoke。 |
| 不可直接生产（模型/节点待确认） | `qwen3-tts-custom-voice`, `shot-check-qc`, `sharpness-qc`, `paste-face-validate` | models 为空或依赖节点运行时下载/内置节点待确认；不满足生产预取+校验约束。 |

## 3. 仍需完成 / 已确认

1. B 类 `models.json` 已补齐 sha256/size/source/target；Flux2 9B 已补 ModelScope 镜像源（优先 modelscope），HF 保留为备源（gated）。仍需在目标运行环境做模型可达性+smoke。
2. C 类策略已确认：`shot-check-qc/sharpness-qc/paste-face-validate` 为无模型 workflow，允许 `models=[]` 放行生产（需 smoke）。`qwen3-tts-custom-voice` 已按 C2 改为显式 ModelScope 模型清单（sha256/size/target/sources），不依赖运行时自动下载。
3. `ComfyUI-Qwen-TTS` dirty（2 文件）已导出 patch，并已接入 `products/workflow-worker-wd261202/Dockerfile` 在 clean checkout 后自动 apply（可复现构建）。`minimax-h3-lipsync` 的 `ComfyMathExpression` 已补本地节点 `products/workflow-worker-wd261202/custom_nodes/ComfyUI-ComfyMathExpression`（safe eval），bundle/manifest/Dockerfile 已同步。
4. 在 WD worker / OpenChamber-dev 镜像上逐条做最小参数 smoke（至少 A/B 类先行）。
5. 通过 gpurun `upload-url/register/publish` 发布，不手工改线上容器。

## 4. custom_nodes 规范化建议（执行口径，已确认）

- 基线：`WD261202/custom_nodes/`（已含 7 个节点目录）。
- git 节点锁 `repo+commit`；dirty 必须出 patch/fork。锁定清单见 `products/workflow-worker-wd261202/custom_nodes_packages/manifest.json`。
- 每个节点产物：`custom_nodes_packages/<name>-<ref7>.tar.zst` + sha256 + `manifest.json`（source/ref/commit/dirty/sha256/requirements/patches）。
- 构建期安装 requirements；运行期禁止 pip/git。
- 运行时默认解整体 `custom_nodes.tar.zst`（已确认可接受）；按 workflow 按需解压作为后续增强（需 worker 代码改动，当前不做）。

## 4. 发布门槛（单条 bundle）

- bundle 文件完整（workflow/params/schema/models/resources/bundle/custom_nodes.json/README）。
- 每个模型可下载、sha256 校验通过、落盘 target 正确。
- 镜像内 custom_nodes 满足 `custom_nodes.json`。
- smoke 产出结果并回调成功。
- gpurun 侧已注册/发布版本与价格规则。
