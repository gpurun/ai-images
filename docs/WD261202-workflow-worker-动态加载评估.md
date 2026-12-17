# WD261202 × `feat/product-worker` 动态加载评估（结论）

## 评估对象
- 分支设计：`origin/feat/product-worker`（`docs/dynamic-workflow-product-plan.md`、`products/workflow-worker/*`）
- 现状资产：`WD261202/`（16 个 workflow JSON、`MODEL_MANIFEST.txt`/`ENV_MANIFEST.txt`、custom_nodes 源码、restore/install/start 脚本）
- 对照基线：现有 `engine/comfyui:v0.49.0-torch2.8` / `products/video-minimax-h3-singularity`

## 分支方案的关键机制（事实）
- `workflow-worker` 以 `engine/comfyui:v0.49.0-torch2.8` 为底，镜像内含 Worker API（8080）+ ComfyUI（8188），不含计价/支付/大模型权重。
- 运行时动态加载：Worker 通过外部 API 拉取 workflow bundle（`workflow.json/models.json/resources.json`）→ 校验/缓存 → 按 `models.json` 下载模型（HF/ModelScope/OSS 顺序回退、sha256、缓存锁、原子落盘、目标路径限制在 `WEIGHTS_ROOT`）→ 全部就绪后再执行 ComfyUI → 上传结果/回调。
- 支持 `WORKFLOW_ID` 启动时预拉取绑定 workflow+models 并安装到 ComfyUI workflows 目录（serve/bootstrap 模式）；也有 `/internal/workflows/sync`、`/internal/jobs`。
- 明确边界：**动态的是 workflow 包与模型权重；节点/系统依赖/Python依赖不在运行时动态安装**（需镜像内置）。

## WD261202 工作流与模型现状（事实）
- 工作流 16 条：Flux2 出图/锁脸、H3 出片/对口型/首尾帧、4x 超分、比脸/多角色比脸/清晰度/穿帮质检、Qwen3TTS 配音、QwenImage 出图、2 条验证流、2 条 legacy。
- 节点能力覆盖：ComfyUI 核心节点 + `VHS_*` + `MiniMaxH3ReferenceToVideo/AddGuide/ImageToVideo/VAEDecodeAudio` + `MRV7QA`（比脸/质检）+ `FB_Qwen3TTSCustomVoice/SaveAudio` + KJ/rgthree 等；对应 custom_nodes 大部分在包内。
- 模型分两类：4 个“必下”千问家族（可 ModelScope 下载）+ Flux2/H3/超分/人脸/音频VAE/LoRA 等“仙宫云内容库”（清单未给通用下载源，且路径分散 `/root/qwenimg`、`/root/h3models`、`/root/ComfyUI2/models`）。
- 备份环境基线：ComfyUI commit `a14e815`（2026-11-27）、Python 3.12.16、torch 2.15.0/cu130 相关栈；与分支 worker 基线（ComfyUI v0.49.0 + torch 2.8.0+cu129）不同。
- WD261202 仅提供裸机 restore/install/start 与模型清单；未提供 workflow-worker 所需的 bundle API/`models.json` source 结构/上传回调对接。

## 总判断
**可以在 1 个（优先）/最多 2 个基础镜像中实现同镜像动态加载多个 WD261202 工作流；但不能直接拿现成 `workflow-worker` 镜像不改造就跑通 WD261202 全量。** 动态加载机制本身匹配，主要工作是：做 WD 定制 worker 镜像（内置 custom_nodes）、把 workflow+模型清单包装成 worker 可消费的 bundle/manifest、补齐模型可达来源并统一路径。

## 工作流分类（按 `origin/feat/product-worker` 方案可实施性）

> 分类口径：以“是否可按该方案落地（同一/有限多 worker 镜像 + 运行时动态下载 workflow bundle/模型）”为准；**不是**指不做任何改造就能跑。
> - **A. 现在就可实施**：节点/模型形态与现有方案直接兼容，只需按方案做标准打包（bundle+`models.json`+外部 API）并用包含对应节点的 WD worker 镜像即可。
> - **B. 有条件才可实施**：方案支持，但依赖额外条件（补模型可达源/sha256、补齐节点入镜、路径/基线兼容性验证、显存/资源配置、输入资产约定等）。
> - **C. 当前完全无法实现**：在现有方案边界内无法落地（非动态加载/非 ComfyUI 执行问题，或缺关键不可获得资产且无替代）；本次 WD261202 16 条中 **无**。

### A. 现在就可实施（按方案做标准打包即可，优先落地）

| 工作流 | 依据 | 实施要点 |
|---|---|---|
| `V7WF_15_出图_QwenImage.api.json` | 全部为 ComfyUI 核心节点；3 个模型（`qwen_image_fp8_e4m3fn` / `qwen_2.5_vl_7b_fp8_scaled` / `qwen_image_vae`）均在 WD `dl_models.sh` 中有 ModelScope 可达下载源，且文件名与工作流一致。 | 将现有 dl_models.sh 条目转换为 worker `models.json`（source=modelscope/hf/oss，补 sha256/target 到 `/models/diffusion_models|text_encoders|vae`）；打包 workflow bundle；用含 worker API 的 ComfyUI 镜像即可动态加载执行。 |
| `WD261202_贴脸验证工作流.api.json` | 全部为 ComfyUI 核心节点（`LoadImage/LoadImageMask/ImageCompositeMasked/SaveImage`）；不依赖模型权重下载。 | 仅需 bundle 化并约定输入图/mask 的注入方式（对象存储/挂载/参数绑定）；可作为 worker 镜像冒烟验证流。 |

> 说明：以上“现在就可实施”默认前提是按方案完成**标准落地动作**：制作 WD worker 镜像（含 ComfyUI+所需节点、worker 代码）、提供外部 bundle API、把 WD 清单转换为 `models.json`。这些是方案本身要求，不计为额外阻塞。

### B. 有条件才可实施（方案可行，需补齐条件）

| 工作流 | 主要阻塞条件 | 需要满足的条件 |
|---|---|---|
| `V7WF_01_出图_Flux2_9B.api.json` | 核心节点可直接执行，但 Flux2 三件模型在 WD 清单标注“仙宫云内容库”，无通用下载源/sha256。 | 提供 `flux-2-klein-9b-fp8.safetensors` / `qwen_3_8b_fp8mixed.safetensors` / `flux2-vae.safetensors` 的 HF/ModelScope/OSS 可达源+sha256；生成 `models.json`（target 到 `/models/diffusion_models|text_encoders|vae`）。 |
| `V7WF_02_锁脸_Flux2_9B.api.json` | 同 V7WF_01 的 Flux2 模型来源缺口；且有参考图输入。 | 同 V7WF_01；补参考图输入参数绑定（job params/对象存储→ComfyUI input）。 |
| `_legacy_V7WF_01_出图_Flux2_9B.api.json` | 同 V7WF_01（Flux2 模型来源缺口）。 | 同 V7WF_01；作为 legacy bundle 单独版本化。 |
| `_legacy_V7WF_02_锁脸_Flux2_9B.api.json` | 同 V7WF_02（Flux2 模型来源缺口+参考图输入）。 | 同 V7WF_02。 |
| `V7WF_03_出片_H3.api.json` | 依赖 `comfyui-minimax-h3-audio-T8` 自定义节点（`MiniMaxH3ReferenceToVideo`/音频VAE链）；H3 模型+音频VAE为仙宫云内容库；显存/时长资源高。 | WD worker 镜像内置 H3-T8 节点及依赖；补齐 H3 diffusion/text_encoder/video_vae/audio_vae(+LoRA可选) 可达源+sha256+manifest；`resources.json` 声明 GPU/VRAM/超时；验证 torch/cu129 与节点兼容。 |
| `V7WF_04_对口型_H3.api.json` | 除 V7WF_03 条件外，还含 `ComfyMathExpression`（WD包内未见独立节点实现，来源待确认）与 `VHS_LoadAudio`+音频资产输入。 | 同 V7WF_03；确认/补齐 `ComfyMathExpression` 所属节点并入镜（或用镜像内等价节点改写）；音频/参考图输入按 job 参数+对象存储供给。 |
| `V7WF_06_首尾帧_H3.api.json` | 依赖 H3 自定义节点（`MiniMaxH3ImageToVideo`）与 H3 模型。 | 同 V7WF_03；补齐首尾帧输入绑定与 resources。 |
| `V7WF_05_超分_4x.api.json` | 节点/模型简单，但依赖 `ComfyUI-VideoHelperSuite`（VHS_*）且 upscale 模型来源未在 dl_models 覆盖；输入是视频资产。 | WD worker 镜像内置 VHS；补 `4x-UltraSharp.pth` 可达源+sha256 manifest；定义视频输入/输出对象存储路径。 |
| `V7WF_07_比脸质检.api.json` | 依赖 `ComfyUI-MRV7QA`（`MRFaceMatch`）+ VHS；人脸模型（`yunet.onnx`、`insightface buffalo_l`）为仙宫云内容库；MRV7QA 代码含固定相对路径假设。 | 镜像内置 MRV7QA/VHS；将 yunet/buffalo_l(及SFace兜底)纳入 manifest 或镜像固定资源并校验路径；提供视频输入绑定。 |
| `V7WF_11_穿帮检测.api.json` | 依赖 MRV7QA（`MRShotCheck`）+ VHS。 | 镜像内置 MRV7QA/VHS；确认运行时依赖；视频输入走对象存储/挂载。 |
| `V7WF_12_多角色比脸.api.json` | 依赖 MRV7QA（`MRFaceMatchMulti`）+ 人脸检测模型。 | 同 V7WF_07；定义多参考图输入绑定规则。 |
| `V7WF_13_清晰度质检.api.json` | 依赖 MRV7QA（`MRSharpCheck`）+ VHS。 | 镜像内置 MRV7QA/VHS；确认依赖与输入约定。 |
| `V7WF_09_台词配音_Qwen3TTS.api.json` | 依赖 `ComfyUI-Qwen3-TTS`（`FB_Qwen3TTSCustomVoice`）；TTS 模型未在 WD manifest/dl_models 覆盖；音频依赖重（torch/torchaudio/soundfile/librosa）。 | 镜像内置 Qwen3-TTS 节点及 requirements；补齐 TTS 模型可达源+sha256+manifest；验证与基础镜像 torch/torchaudio/cu129 兼容；定义音频输出上传。 |
| `WD261202_Edit2511验证工作流.api.json` | 含核心编辑节点但模型侧有缺口：`qwen_image_edit_2511_fp8mixed` 虽在 dl_models 有 ModelScope 源，仍需转 worker manifest 并补 sha256；另依赖 text_encoder/VAE。 | 生成完整 `models.json`（含 edit2511+qwen_2.5_vl_7b_fp8_scaled+qwen_image_vae）；定义参考图输入绑定。 |

### C. 完全无法实现（当前）

| 工作流 | 原因 |
|---|---|
| 无 | 本次 16 条均为 ComfyUI workflow 资产，且节点/模型类型在方案可覆盖范围内；不存在必须依赖方案外闭源平台能力、也不存在“无模型无替代且无法获取”的硬阻塞。 |

## 共用基础镜像建议（对应分类）

| 镜像方案 | 可覆盖工作流 | 说明 |
|---|---|---|
| **1 个 WD 通用 worker 镜像（优先）** | A+B 全部 16 条 | 基于 `engine/comfyui:v0.49.0-torch2.8` 扩展，内置 WD 全量 custom_nodes + 依赖；模型/工作流全部运行时动态加载。先用 A 类做冒烟，再逐步把 B 类补齐为可上线。 |
| **2 个 worker 镜像（兜底）** | 镜像1（视频/H3/质检）：V7WF_03/04/06/05/07/11/12/13；镜像2（图像/TTS/验证/legacy）：V7WF_01/02/15/09/Edit2511/贴脸验证/_legacy_01/_legacy_02 | 仅在 H3-T8 或 Qwen3TTS 与其他节点存在不可调和的 torch/CUDA/依赖冲突时采用。 |

## 实施缺口（影响 B 类转 A 类）
1. **镜像缺口**：现 `workflow-worker` 未安装 WD custom_nodes；需产出 WD 定制 Dockerfile（至少含 VHS、H3-T8、MRV7QA、Qwen3-TTS、KJNodes、rgthree）。
2. **Manifest 缺口**：`MODEL_MANIFEST.txt`/`dl_models.sh` 需转换为 worker `models.json`（source/uri/sha256/target/size）。
3. **模型来源缺口**：Flux2/H3/超分/人脸/TTS/LoRA 等“仙宫云内容库”需迁移到 HF/ModelScope/OSS 可达源。
4. **路径缺口**：统一 `/models`（worker）与 ComfyUI `models/*`；兼容原 `/root/qwenimg`、`/root/h3models` 引用。
5. **基线缺口**：验证 WD 备份环境（torch 2.15/cu130）与 worker 基线（torch 2.8/cu129）兼容性；必要时单独基线镜像。
6. **协议/输入缺口**：裸 `*.api.json` 需封装为 bundle；参考图/视频/音频/mask 输入需定义参数绑定与对象存储注入方式。

## 最终一句话
**16 条 workflow 中：2 条可按方案直接进入标准打包实施（A：`V7WF_15_出图_QwenImage`、`WD261202_贴脸验证工作流`），14 条可在补齐节点入镜/模型源/路径与兼容性条件后按同方案实施（B），0 条完全无法实现（C）；整体适合“1 个通用 WD worker 镜像 + 动态 workflow/模型加载”，冲突时最多拆 2 个。**
