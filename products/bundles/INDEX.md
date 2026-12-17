# Product bundle index

本目录包含两类 bundle：

- **Workflow bundle**：16 个 WD261202 工作流，一个工作流一个英文子目录，供 `workflow-worker` 动态加载。
- **Service bundle**：15 个已有镜像产品，一个产品一个英文子目录，使用镜像自带运行时通过 Docker Compose 启动，不进入 `workflow-worker` 的 `/internal/jobs` 流程。

机器可读索引：`products/bundles/index.json`。`_qwen-image-21-shared` 是 Qwen-Image-2.1 的共享构建资产，不是独立部署产品，因此未作为 bundle 收录。

## Workflow bundle 使用方式

```bash
cd products/bundles/<bundle-dir>
./run.sh
./run-ui.sh
```

- API 提交：`POST /internal/jobs`，参数名见各 bundle 的 `README.md` / `params.json`。
- 状态查询：`GET /internal/jobs/{job_id}`。
- Bundle 列表：`GET /internal/workflows`。
- 发布后下载：`GET /api/internal/workflow-bundles/{workflow_id}/{version}` 与 `/models`。

## Service bundle 使用方式

```bash
cd products/bundles/<service-dir>
cp .env.example .env
./run.sh up
./run.sh logs
./run.sh down
```

Service bundle 的 `params.json` 记录 API 入口和示例请求，`schema.json` 记录可调环境变量，`models.json` 记录模型来源与目标路径。运行时镜像由 `bundle.json` / `manifest.json` 指定。

## Workflow bundles

| workflow_id | directory | class | README |
|---|---|---|---|
| `_legacy_V7WF_01_出图_Flux2_9B` | `flux2-klein-9b-txt2img-legacy/` | B | [Flux2 Klein 9B 文生图（Legacy KSampler）](flux2-klein-9b-txt2img-legacy/README.md) |
| `_legacy_V7WF_02_锁脸_Flux2_9B` | `flux2-klein-9b-face-lock-legacy/` | B | [Flux2 Klein 9B 参考图锁脸（Legacy KSampler）](flux2-klein-9b-face-lock-legacy/README.md) |
| `V7WF_01_出图_Flux2_9B` | `flux2-klein-9b-txt2img/` | B | [Flux2 Klein 9B 文生图（新版采样）](flux2-klein-9b-txt2img/README.md) |
| `V7WF_02_锁脸_Flux2_9B` | `flux2-klein-9b-face-lock/` | B | [Flux2 Klein 9B 参考图锁脸（新版采样）](flux2-klein-9b-face-lock/README.md) |
| `V7WF_03_出片_H3` | `minimax-h3-ref-to-video/` | B | [MiniMax H3 参考图生视频（含音频）](minimax-h3-ref-to-video/README.md) |
| `V7WF_04_对口型_H3` | `minimax-h3-lipsync/` | B | [MiniMax H3 音频驱动对口型视频](minimax-h3-lipsync/README.md) |
| `V7WF_05_超分_4x` | `video-upscale-4x/` | B | [视频 4x 超分与缩放](video-upscale-4x/README.md) |
| `V7WF_06_首尾帧_H3` | `minimax-h3-first-last-frame/` | B | [MiniMax H3 首尾帧生视频](minimax-h3-first-last-frame/README.md) |
| `V7WF_07_比脸质检` | `face-match-video-qc/` | B | [视频人脸一致性质检](face-match-video-qc/README.md) |
| `V7WF_09_台词配音_Qwen3TTS` | `qwen3-tts-custom-voice/` | B | [Qwen3-TTS 自定义音色配音](qwen3-tts-custom-voice/README.md) |
| `V7WF_11_穿帮检测` | `shot-check-qc/` | B | [视频穿帮/镜头质量检测](shot-check-qc/README.md) |
| `V7WF_12_多角色比脸` | `multi-face-match-qc/` | B | [多角色人脸匹配质检](multi-face-match-qc/README.md) |
| `V7WF_13_清晰度质检` | `sharpness-qc/` | B | [视频清晰度/模糊检测](sharpness-qc/README.md) |
| `V7WF_15_出图_QwenImage` | `qwen-image-txt2img/` | A | [Qwen-Image 文生图](qwen-image-txt2img/README.md) |
| `WD261202_Edit2511验证工作流` | `qwen-image-edit-2511-validate/` | B | [Qwen-Image Edit 2511 图片编辑验证](qwen-image-edit-2511-validate/README.md) |
| `WD261202_贴脸验证工作流` | `paste-face-validate/` | A | [贴脸图像合成验证（无模型）](paste-face-validate/README.md) |

## Service bundles

| service_id | directory | runtime | README |
|---|---|---|---|
| `qwen-image-21-comfyui-4090-24g` | `qwen-image-21-comfyui-4090-24g/` | ComfyUI 4090 24G | [Qwen-Image-2.1 ComfyUI 4090 24G](qwen-image-21-comfyui-4090-24g/README.md) |
| `qwen-image-21-comfyui-48g` | `qwen-image-21-comfyui-48g/` | ComfyUI 48G | [Qwen-Image-2.1 ComfyUI 48G](qwen-image-21-comfyui-48g/README.md) |
| `qwen-image-21-comfyui-5090` | `qwen-image-21-comfyui-5090/` | ComfyUI 5090 | [Qwen-Image-2.1 ComfyUI 5090](qwen-image-21-comfyui-5090/README.md) |
| `qwen-image-21-diffusers-4090-24g` | `qwen-image-21-diffusers-4090-24g/` | Diffusers API 4090 24G | [Qwen-Image-2.1 Diffusers API 4090 24G](qwen-image-21-diffusers-4090-24g/README.md) |
| `qwen-image-21-diffusers-48g` | `qwen-image-21-diffusers-48g/` | Diffusers API 48G | [Qwen-Image-2.1 Diffusers API 48G](qwen-image-21-diffusers-48g/README.md) |
| `qwen-image-21-diffusers-5090` | `qwen-image-21-diffusers-5090/` | Diffusers API 5090 | [Qwen-Image-2.1 Diffusers API 5090](qwen-image-21-diffusers-5090/README.md) |
| `video-minimax-h3-singularity` | `video-minimax-h3-singularity/` | ComfyUI | [MiniMax H3 Singularity Video](video-minimax-h3-singularity/README.md) |
| `video-vdn-minimax-h3` | `video-vdn-minimax-h3/` | SGLang / Diffusers | [VDN MiniMax H3 Video](video-vdn-minimax-h3/README.md) |
| `deepseek-v4-1-flash` | `deepseek-v4-1-flash/` | SGLang | [DeepSeek V4.1 Flash](deepseek-v4-1-flash/README.md) |
| `glm-5-3` | `glm-5-3/` | SGLang | [GLM 5.3](glm-5-3/README.md) |
| `glm-5-3-flash` | `glm-5-3-flash/` | SGLang | [GLM 5.3 Flash](glm-5-3-flash/README.md) |
| `jev-27b-vl` | `jev-27b-vl/` | vLLM | [JEV 27B VL](jev-27b-vl/README.md) |
| `jev-9b` | `jev-9b/` | vLLM | [JEV 9B](jev-9b/README.md) |
| `qwen3-8-27b` | `qwen3-8-27b/` | SGLang | [Qwen3 8B Serving Template](qwen3-8-27b/README.md) |
| `qwen3-8-flash-next` | `qwen3-8-flash-next/` | SGLang | [Qwen3.8 Flash Next](qwen3-8-flash-next/README.md) |
