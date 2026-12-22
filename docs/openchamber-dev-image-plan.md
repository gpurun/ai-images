# OpenChamber + ComfyUI 开发镜像方案（K8s Pod）

> 状态：**部分落地（MVP）**。  
> 已落地：`products/workflow-worker-openchamber-dev/`（s6-overlay + OpenChamber + ComfyUI + worker + custom_nodes 启动解压 + comfyui-workflow skill）。  
> 待补：MCP/浏览器面板配置模板、OpenCode 配置模板、Pod YAML 示例文件、远程连接鉴权加固清单。  
> 目标：把 OpenChamber 加入镜像，作为 **ComfyUI 工作流开发/调试镜像**；本地 OpenChamber Desktop 连接 K8s Pod 中的 OpenChamber，通过 skills / MCP / 浏览器能力完成 Pod 内 ComfyUI 工作流的设计、修改与验证。

---

## 0. 现状确认（基于当前仓库镜像）

**结论：当前构建的 ComfyUI / workflow-worker 镜像已经包含 ComfyUI Web UI。**

| 镜像/层 | 依据 | Web UI |
|---|---|---|
| `engines/comfyui` | `Dockerfile` 暴露 `EXPOSE 8188`；`entrypoint.sh` 默认执行 `python main.py --listen 0.0.0.0 --port ${COMFYUI_PORT:-8188}` | 有，`8188` |
| `products/video-minimax-h3-singularity` | 继承 `engine/comfyui`，`entrypoint-comfyui.sh` 启动 `python main.py --listen ${HOST} --port ${PORT}` | 有，`8188` |
| `products/workflow-worker` | 继承 `engine/comfyui`，`EXPOSE 8080 8188`；entrypoint 后台启动 ComfyUI，等待 `/system_stats` ready 后再启动 Worker API | 有，`8188`（ComfyUI UI）+ `8080`（Worker API） |
| `products/workflow-worker-wd261202` | 继承 `engine/comfyui`，同样 `EXPOSE 8080 8188`，复用 workflow-worker entrypoint；增加 WD custom nodes/bundles | 有，`8188` + `8080` |

因此本方案**不需要重新引入 ComfyUI Web UI**，只需在新开发镜像中保留现有 ComfyUI 启动链路，并把访问方式收敛为“Pod 内 localhost + port-forward/OpenChamber 浏览器访问”。

---

## 1. 背景与目标

### 1.1 现状（仓库已有基础）

仓库已经具备 ComfyUI 工作流执行镜像的基础能力：

- `engines/comfyui/Dockerfile`：ComfyUI `v0.49.0` + PyTorch 2.8.0/cu129，提供 `8188` Web UI。
- `products/workflow-worker/`：通用 Worker 镜像（`8080` 内部 API + 本地 ComfyUI `8188`），负责 workflow bundle 下载、模型下载/缓存、执行、回调；明确 **不含价格/支付/用户业务逻辑**。
- `products/workflow-worker-wd261202/`：在 workflow-worker 基础上烘入 WD261202 所需 custom nodes 与本地 workflow bundles，适合作为“固定镜像 + 动态加载 workflow/模型”的开发/验证底座。
- `docs/dynamic-workflow-product-plan.md`：已明确“执行镜像只管执行、业务/计费单独应用”的边界。

这意味着：ComfyUI 运行、workflow bundle、模型缓存、Worker API 已有落点；缺的是一个**面向开发者/Agent 的 OpenChamber 远程工作台**。

### 1.2 目标

1. 提供一个开发镜像，在 Pod 内同时运行 OpenChamber + ComfyUI（可选同时带 workflow-worker）。
2. 本地 OpenChamber Desktop 可连接到 Pod 内 OpenChamber 服务，获得远程工作区会话。
3. 在 Pod 内通过 skills / MCP / shell / 文件工具完成 ComfyUI workflow 的设计、修改、验证。
4. 可在 OpenChamber 浏览器中打开 ComfyUI UI（`http://127.0.0.1:8188` 或 Pod 内地址）进行人工验证；Agent 也可用浏览器能力做页面级验证。
5. 不把计费/订单/支付逻辑带入镜像；开发镜像与生产执行镜像边界清晰。

### 1.3 非目标

- 不在本镜像中实现业务计费、报价、支付、退款。
- 不把大模型权重烘入镜像。
- 不把 OpenChamber 作为对公网匿名开放的管理面。
- 不在运行时动态 `pip install` / `git clone` custom nodes 作为生产路径（节点应 baked-in；workflow/模型动态加载）。
- 自定义节点**构建时压缩交付**（镜像内只保留压缩包），**启动时解压**到目标目录（由 s6 oneshot 完成）。

---

## 2. 目标架构

```text
本地开发机
  ├─ OpenChamber Desktop
  │    └─ 连接远程 OpenChamber Server（HTTPS / port-forward / 内网入口）
  └─ 浏览器（可选，直接看 ComfyUI / Worker）

K8s Pod（开发镜像，s6-overlay 作为 PID 1 管理多进程）
  ├─ OpenChamber Server  (:4096, 对 Desktop 暴露)
  ├─ OpenCode / Agent runtime（由 OpenChamber 管理/调用，按实际发行方式）
  ├─ ComfyUI             (:8188, 自带 Web UI；默认仅 Pod 内/本地回环）
  ├─ workflow-worker API (:8080, 可选，仅内部调试）
  ├─ skills              (/opt/openchamber/skills；MCP/浏览器配置按后续模板补充）
  └─ 共享目录
       ├─ /workspace      (代码/工作流/文档，git worktree)
       ├─ /models         (模型缓存，PVC)
       ├─ /output         (ComfyUI 输出，PVC)
       ├─ /input          (输入素材，PVC)
       └─ /var/lib/worker (bundle/model/job 缓存，PVC)

对象存储 / 模型仓库（外部）
  ├─ workflow bundles
  └─ model weights
```

### 2.1 职责边界

| 组件 | 负责 | 不负责 |
|---|---|---|
| OpenChamber Desktop | 本地 UI、连接远程会话、发起交互 | 不运行 GPU 推理 |
| OpenChamber Server（Pod） | 会话、工作区、Agent、浏览器面板、终端/工具调用 | 不承载业务计费 |
| ComfyUI | workflow 编辑/执行/节点 API | 不管理用户订单 |
| workflow-worker（可选） | 按 bundle/job 执行、模型准备、回调 | 不暴露公网业务 API |
| skills/MCP | 给 Agent 提供稳定操作入口（workflow/ComfyUI/校验） | 不替代底层服务 |

---

## 2.2 远程连接方案（本地 OpenChamber -> Pod OpenChamber）

> 目标：本地 OpenChamber Desktop/CLI 连接 K8s Pod 内的 OpenChamber，用同一套 UI/Agent 操作 Pod 内工作区与 ComfyUI。

参考（OpenChamber 官方文档/README）：
- `Connect a Device`：`https://docs.openchamber.dev/connect-devices/`（设备配对 QR / `openchamber connect-url --port 3000 --qr` / `--relay`）
- `Remote instances`/Machines：`https://docs.openchamber.dev/remote-instances/`（配对、直连地址、SSH）
- `Private Relay`：`https://docs.openchamber.dev/private-relay/`（Anywhere 走端到端加密中继）
- CLI：`openchamber serve --host 0.0.0.0 --port 4096 --ui-password ...`（见 README）

### 推荐路径（按安全/易用排序）

1. **本地 Desktop + SSH/直连地址（内网/跳板）**（推荐开发默认）
   - Pod 暴露 OpenChamber `4096` 仅在集群内；本地通过 `kubectl port-forward pod/<name> 4096:4096` 或 SSH 跳板转发后，在 Desktop 中添加 Machine（地址 `http://127.0.0.1:4096`）或使用配对链接。
   - 优点：不暴露公网入口；与现有 K8s 权限模型一致。
2. **配对链接/QR（OpenChamber 原生）**
   - Pod 内服务已启动时，在可访问该实例的 UI 中生成 QR/链接；或在 Pod 内执行 `openchamber connect-url --port 4096 --qr`（仅本地网络）/`openchamber connect-url --relay --qr`（Anywhere）。
   - `--relay` 适合 Pod 无法被本地直连时（通过 OpenChamber Private Relay，端到端加密）；需要确认镜像内 OpenChamber 版本/网络允许外联。
3. **反向代理/Tailscale/VPN（团队环境）**
   - 通过内网网关暴露 OpenChamber（必须加 UI 密码/SSO/VPN）；ComfyUI/Worker 仍只监听 localhost。

### Pod 内必须满足的条件

- OpenChamber 监听 `0.0.0.0:4096`（容器内）。
- 设置 `OPENCHAMBER_UI_PASSWORD`（或等效鉴权）；禁止无鉴权暴露。
- 本地到 Pod 的链路二选一：port-forward / VPN / 内网反代 / OpenChamber relay。
- ComfyUI `8188`、Worker `8080` 继续绑定 `127.0.0.1`，仅供 Pod 内 Agent/浏览器/调试使用。

## 3. 镜像方案

### 3.1 新产品镜像（建议）

新增产品：`products/workflow-worker-openchamber-dev/`

建议分两档（可按资源取舍）：

| 镜像 | 基础 | 用途 |
|---|---|---|
| `product/workflow-worker-wd261202-openchamber-dev` | `product/workflow-worker-wd261202`（或同等 Dockerfile 分层） | WD261202/定制节点工作流开发验证，开箱即用 |
| `product/workflow-worker-openchamber-dev` | `product/workflow-worker` | 通用 ComfyUI workflow 开发底座 |

优先做 WD261202 变体：它已经包含 WD 节点与转换后的 bundles，最贴合“设计/修改/验证”实际工作流。

### 3.2 Dockerfile 分层（方案）

```dockerfile
# syntax=docker/dockerfile:1
ARG BASE_IMAGE=ghcr.io/gpurun/product/workflow-worker-wd261202:v0.1-wd261202
FROM ${BASE_IMAGE}

ARG S6_OVERLAY_VERSION=3.2.0.2
ARG OPENCHAMBER_VERSION=<pin>

# 1) s6-overlay（多进程 PID 1）
ADD https://github.com/just-containers/s6-overlay/releases/download/v${S6_OVERLAY_VERSION}/s6-overlay-noarch.tar.xz /tmp/
ADD https://github.com/just-containers/s6-overlay/releases/download/v${S6_OVERLAY_VERSION}/s6-overlay-x86_64.tar.xz /tmp/
RUN apt-get update && apt-get install -y --no-install-recommends xz-utils ca-certificates curl git openssh-client jq \
    && tar -C / -Jxpf /tmp/s6-overlay-noarch.tar.xz \
    && tar -C / -Jxpf /tmp/s6-overlay-x86_64.tar.xz \
    && rm -rf /tmp/s6-overlay-*.tar.xz /var/lib/apt/lists/*

# 2) OpenChamber / OpenCode（按发行方式二选一，版本 pin）
#    - npm/bun 安装 openchamber + opencode CLI；或
#    - 拷贝 release 二进制
# RUN ... install openchamber==${OPENCHAMBER_VERSION} opencode==<pin> ...

# 3) 开发辅助工具（不含模型）
#    - python 调试工具：ruff/pytest/httpx（可选，避免镜像过胖）
#    - comfyui workflow 校验脚本（仓库内 tools 可复制）

# 4) 自定义节点：构建期“安装依赖 -> 打包压缩 -> 删除展开目录”，运行时由 s6 解压
#    目的：减少最终镜像层体积（去掉 git 历史/中间文件的重复层；压缩后只保留一个归档层）
#    归档格式建议：tar.zst（优先，解压快/压缩比好）或 tar.gz（兼容）
COPY products/workflow-worker-openchamber-dev/custom-nodes/ /tmp/custom-nodes-src/
RUN set -eux; \
    apt-get update && apt-get install -y --no-install-recommends zstd && rm -rf /var/lib/apt/lists/*; \
    mkdir -p /opt/comfyui-assets; \
    # 示例：将需要 baked-in 的 custom_nodes 打包（含 WD 节点/本地节点/requirements 安装后的源码）
    tar --zstd -cf /opt/comfyui-assets/custom_nodes.tar.zst -C /tmp custom-nodes-src; \
    rm -rf /tmp/custom-nodes-src

# 5) s6 service 定义 + skills
COPY products/workflow-worker-openchamber-dev/s6/ /etc/s6-overlay/
COPY products/workflow-worker-openchamber-dev/skills/ /opt/openchamber/skills/

ENV OPENCHAMBER_HOST=0.0.0.0 \
    OPENCHAMBER_PORT=4096 \
    OPENCHAMBER_DATA_DIR=/var/lib/openchamber \
    OPENCHAMBER_WORKSPACE_DIR=/workspace \
    COMFYUI_PORT=8188 \
    COMFYUI_LISTEN_HOST=127.0.0.1 \
    WORKER_API_PORT=8080 \
    ENABLE_WORKER_API=1 \
    ENABLE_COMFYUI=1 \
    S6_KEEP_ENV=1

EXPOSE 4096 8080 8188
VOLUME ["/workspace", "/models", "/output", "/input", "/var/lib/openchamber", "/var/lib/worker"]
ENTRYPOINT ["/init"]
CMD []
```

> 说明：OpenChamber 的具体安装包名/启动命令以实际发行方式为准（npm 包、二进制或镜像内置分发）。实施时需 pin 版本，避免 `latest` 漂移；s6-overlay 版本同样 pin。

### 3.3 进程模型（s6-overlay）

开发镜像需要多个长驻进程，统一使用 **s6-overlay** 作为 PID 1 管理（不再使用 bash entrypoint 手工后台拉起）。

#### 3.3.1 为什么选 s6

- 多进程容器里信号、僵尸进程、退出码处理比 bash `&` + `wait` 稳健。
- 每个服务独立 `run`/`finish` 脚本，日志和重启策略清晰。
- 可用 `oneshot` 做初始化（目录/软链/权限），用 `longrun` 管理常驻服务。
- 兼容现有镜像：保留 ComfyUI/Worker 原启动命令，只把它们放进 s6 service。

#### 3.3.2 服务拓扑

```text
/init (s6-overlay PID 1)
  ├─ oneshot: init-dirs          # 创建目录、软链 /models -> ComfyUI models、权限
  ├─ oneshot: init-custom-nodes  # 解压自定义节点包到 /opt/ComfyUI/custom_nodes
  ├─ oneshot: init-opencode      # 生成/合并 OpenCode/OpenChamber 配置与 MCP 模板
  ├─ longrun: comfyui            # ComfyUI Web UI (8188)
  ├─ oneshot: wait-comfyui       # 等待 http://127.0.0.1:8188/system_stats ready
  ├─ longrun: worker             # workflow-worker API (8080，可选)
  └─ longrun: openchamber        # OpenChamber Server (4096)
```

实际已落地目录（MVP）：

```text
products/workflow-worker-openchamber-dev/
  Dockerfile
  README.md
  s6/
    s6-rc.d/{init-dirs,init-custom-nodes,init-opencode,wait-comfyui,comfyui,worker,openchamber,user}/...
    scripts/{init-dirs.sh,init-custom-nodes.sh,init-opencode.sh,wait-comfyui.sh}
  skills/comfyui-workflow/SKILL.md
```

#### 3.3.3 启动顺序与依赖

1. `init-dirs`（oneshot）：创建 `/workspace`、`/models`、`/output`、`/input`、`/var/lib/worker`、`/var/lib/openchamber`；复用 workflow-worker 的模型目录软链逻辑（`/models/* -> /opt/ComfyUI/models/*`，`/output,/input` 软链）。
2. `init-custom-nodes`（oneshot）：解压自定义节点归档到 ComfyUI custom_nodes 目录（默认 `/opt/ComfyUI/custom_nodes`）。
   - 归档位置：`/opt/comfyui-assets/custom_nodes.tar.zst`（或 `.tar.gz`）
   - 解压策略：先解压到临时目录，再原子替换；校验 marker（`.bundle-version`，按归档 sha256）避免每次启动全量覆盖（已在 `init-custom-nodes.sh` 实现）
   - 失败策略：解压失败则容器启动失败（避免 ComfyUI 带缺节点状态启动）
3. `init-opencode`（oneshot）：把镜像内置 skills/MCP 模板合并到 OpenCode 配置目录（不覆盖用户挂载的密钥配置）。
4. `comfyui`（longrun）：启动 ComfyUI Web UI。
   - 命令：`python main.py --listen ${COMFYUI_LISTEN_HOST:-127.0.0.1} --port ${COMFYUI_PORT:-8188}`
   - 工作目录：`/opt/ComfyUI`
5. `wait-comfyui`（oneshot）：轮询 `GET /system_stats`，超时失败则阻止后续依赖服务进入 ready（避免 Worker 在 ComfyUI 未就绪时启动）。
6. `worker`（longrun，可选）：`ENABLE_WORKER_API=1` 时启动 `python -m worker.main`；否则以 no-op/disabled 方式跳过（实现时可用 `s6-svc -O` 或条件脚本）。
7. `openchamber`（longrun）：启动 OpenChamber Server，监听 `0.0.0.0:${OPENCHAMBER_PORT:-4096}`，工作区指向 `/workspace`。

依赖关系：

- `init-custom-nodes` depends on `init-dirs`
- `comfyui` depends on `init-custom-nodes`（确保节点已就位再启动 ComfyUI）
- `wait-comfyui` depends on `comfyui`
- `worker` depends on `wait-comfyui`（仅当启用）
- `openchamber` depends on `init-opencode`（并建议在 `wait-comfyui` 后启动，确保浏览器验证目标可用）

#### 3.3.4 运行/重启策略

| 服务 | 类型 | 失败策略 | 说明 |
|---|---|---|---|
| `init-dirs` | oneshot | 失败即容器启动失败 | 目录/软链不正确会导致后续数据错位 |
| `init-custom-nodes` | oneshot | 失败即容器启动失败 | 节点不完整会导致 workflow 缺节点/加载失败 |
| `init-opencode` | oneshot | 失败即容器启动失败 | 避免 OpenChamber 带错误配置启动 |
| `comfyui` | longrun | 自动重启（有限退避） | 核心执行/UI 组件 |
| `wait-comfyui` | oneshot | 超时失败 | 防止 Worker 抢跑 |
| `worker` | longrun | 自动重启（有限退避） | 可选；失败不应拉垮 ComfyUI UI，但应告警 |
| `openchamber` | longrun | 自动重启（有限退避） | 远程开发入口 |

#### 3.3.6 自定义节点压缩交付与启动解压（新增约束）

目标：减少镜像体积，同时保证 Pod 启动后 ComfyUI 能拿到完整 custom nodes。

**构建期（镜像内）**

- 自定义节点源码/资源在构建阶段准备完成（含必要依赖安装；依赖安装仍在构建期执行，避免运行期 `pip install`）。
- 将最终节点目录打包为压缩归档（推荐 `tar.zst`，备选 `tar.gz`），放入只读资产目录，如：`/opt/comfyui-assets/custom_nodes.tar.zst`。
- 打包后删除展开的源目录（仅保留归档），减少镜像层残留。
- 归档内建议包含版本 marker（例如 `custom_nodes/.bundle-version`）用于启动期幂等判断。
- **体积说明**：若基于已含节点的旧镜像“后处理”打包再删除，仅能保证运行时按归档解压，镜像总尺寸不一定下降（下层已含原文件）。要真正减小发布体积，应在**产出节点的同一构建链**中直接产出归档（不落地展开目录到最终层），或使用 squash/重新构建 base。

**运行期（s6 oneshot `init-custom-nodes`）**

- 启动时检查目标目录 `/opt/ComfyUI/custom_nodes` 与 marker：
  - 若版本一致且关键目录存在：跳过解压（快速启动）。
  - 若版本不一致或目录为空：解压到临时目录并原子切换/覆盖指定节点子目录。
- 解压后做基本校验：归档可读、关键节点目录存在、marker 写入成功。
- 不在运行期下载节点代码；只允许解压镜像内置归档（模型仍按既有策略动态下载/挂载）。

**K8s/持久化注意**

- 若未来把 `/opt/ComfyUI/custom_nodes` 挂载为 PVC，需保留“版本不一致则刷新”逻辑，避免 PVC 旧节点覆盖新镜像。
- 默认建议不持久化 custom_nodes 目录，让镜像内归档成为唯一来源（更可复现）；持久化仅用于临时调试。

信号处理：

- `SIGTERM` 由 s6 接收并向所有 longrun 服务传播。
- `finish` 脚本记录退出码；开发模式下可配置“关键服务退出则容器退出”（`comfyui`/`openchamber` 关键）。
- 禁止服务自行 daemonize；必须前台运行，交给 s6 监管。

#### 3.3.5 模式控制（通过环境变量，而非 bash case）

镜像仍保持一个默认入口 `/init`，通过环境变量控制启用哪些服务：

| 模式 | ENABLE_COMFYUI | ENABLE_WORKER_API | ENABLE_OPENCHAMBER | 说明 |
|---|---:|---:|---:|---|
| `dev`（默认） | 1 | 1 | 1 | OpenChamber + ComfyUI Web UI + Worker |
| `worker` | 1 | 1 | 0 | 兼容现有 worker 执行场景 |
| `serve` | 1 | 0 | 0 | 仅 ComfyUI Web UI |
| `openchamber` | 0/1 | 0 | 1 | 仅调试 OpenChamber（可按需带 ComfyUI） |

> 兼容性说明：现有 `worker`/`serve` 命令习惯可保留为轻量 wrapper（写入环境变量后 exec `/init`），但容器主进程管理统一为 s6。

---

## 4. 目录、卷与配置

### 4.1 卷挂载

| 路径 | 用途 | 建议 |
|---|---|---|
| `/workspace` | 工作区代码、workflow JSON、脚本、文档 | PVC 或 emptyDir+git clone |
| `/models` | ComfyUI/Worker 模型缓存 | PVC（大容量） |
| `/output` | 生成结果 | PVC/对象存储挂载 |
| `/input` | 输入图片/视频/音频 | PVC/对象存储挂载 |
| `/var/lib/worker` | worker SQLite、bundle/model 缓存 | PVC |
| `/var/lib/openchamber` | OpenChamber 状态/会话元数据（按实际路径） | PVC |
| `/root/.config/opencode` | OpenCode/OpenChamber 配置、skills、MCP、凭据引用 | PVC（注意权限） |
| `/root/.local/share/opencode` | 会话/日志数据（按实际需要） | 可选 PVC |

### 4.2 关键环境变量（建议）

```bash
# OpenChamber
OPENCHAMBER_HOST=0.0.0.0
OPENCHAMBER_PORT=4096
OPENCHAMBER_DATA_DIR=/var/lib/openchamber
OPENCHAMBER_WORKSPACE_DIR=/workspace
OPENCHAMBER_LOG_LEVEL=info

# ComfyUI
ENABLE_COMFYUI=1
COMFYUI_LISTEN_HOST=127.0.0.1
COMFYUI_PORT=8188
COMFY_DIR=/opt/ComfyUI
WEIGHTS_ROOT=/models

# Worker（可选）
ENABLE_WORKER_API=1
WORKER_API_HOST=127.0.0.1
WORKER_API_PORT=8080
WORKFLOW_BUNDLE_LOCAL_DIR=/opt/worker/workflow-bundles
WORKFLOW_BUNDLE_CACHE_DIR=/var/lib/worker/bundles
MODEL_CACHE_DIR=/var/lib/worker/models
MODEL_SOURCE_ORDER=hf,modelscope,oss
DATABASE_URL=sqlite+aiosqlite:////var/lib/worker/worker.db

# 下载/凭据（按需注入，不写死）
HF_TOKEN=
MODELSCOPE_TOKEN=
OSS_ENDPOINT=
OSS_ACCESS_KEY_ID=
OSS_ACCESS_KEY_SECRET=
```

约束：

- 密钥只通过 K8s Secret / 环境注入 / OpenChamber secret 工具进入运行时，不写入镜像层。
- `COMFYUI_LISTEN_HOST` 默认 `127.0.0.1`，避免 ComfyUI 无认证管理面直接暴露；需要人工直接访问时通过 port-forward。

---

## 5. K8s 部署方案

### 5.1 Deployment（示意）

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: comfyui-openchamber-dev
spec:
  replicas: 1   # 开发会话建议 1；多副本需拆分状态卷
  selector:
    matchLabels:
      app: comfyui-openchamber-dev
  template:
    metadata:
      labels:
        app: comfyui-openchamber-dev
    spec:
      containers:
        - name: dev
          image: ghcr.io/gpurun/product/workflow-worker-wd261202-openchamber-dev:v0.1
          imagePullPolicy: IfNotPresent
          # ENTRYPOINT 为 /init（s6-overlay）；默认启用 dev 模式服务
          ports:
            - name: openchamber
              containerPort: 4096
            - name: comfyui
              containerPort: 8188
            - name: worker
              containerPort: 8080
          envFrom:
            - secretRef:
                name: comfyui-dev-secrets   # HF_TOKEN/OSS_* 等
          env:
            - name: ENABLE_COMFYUI
              value: "1"
            - name: ENABLE_WORKER_API
              value: "1"
            - name: ENABLE_OPENCHAMBER
              value: "1"
          volumeMounts:
            - name: workspace
              mountPath: /workspace
            - name: models
              mountPath: /models
            - name: output
              mountPath: /output
            - name: worker-data
              mountPath: /var/lib/worker
            - name: openchamber-data
              mountPath: /var/lib/openchamber
          resources:
            limits:
              nvidia.com/gpu: "1"
              cpu: "8"
              memory: "32Gi"
            requests:
              cpu: "4"
              memory: "16Gi"
          readinessProbe:
            httpGet:
              path: /health
              port: 4096
            initialDelaySeconds: 30
            periodSeconds: 10
          livenessProbe:
            httpGet:
              path: /health
              port: 4096
            initialDelaySeconds: 60
            periodSeconds: 20
      volumes:
        - name: workspace
          persistentVolumeClaim:
            claimName: comfyui-dev-workspace
        - name: models
          persistentVolumeClaim:
            claimName: comfyui-models
        - name: output
          persistentVolumeClaim:
            claimName: comfyui-output
        - name: worker-data
          persistentVolumeClaim:
            claimName: comfyui-worker-data
        - name: openchamber-data
          persistentVolumeClaim:
            claimName: openchamber-data
```

> 说明：probe 路径按 OpenChamber 实际健康端点调整；若无 HTTP health，可改为 tcpSocket 或 exec 探测。

### 5.2 Service / 访问

```yaml
apiVersion: v1
kind: Service
metadata:
  name: comfyui-openchamber-dev
spec:
  selector:
    app: comfyui-openchamber-dev
  ports:
    - name: openchamber
      port: 4096
      targetPort: 4096
    - name: comfyui
      port: 8188
      targetPort: 8188
    - name: worker
      port: 8080
      targetPort: 8080
  type: ClusterIP
```

暴露策略（按安全优先级）：

1. **开发首选：`kubectl port-forward`**（不暴露公网）。
   ```bash
   kubectl port-forward svc/comfyui-openchamber-dev 4096:4096 8188:8188
   ```
2. **内网 Ingress / VPN / Tailscale**：仅组织内访问，OpenChamber 必须启用认证。
3. **不建议**：把 8188/8080 直接公网暴露。

---

## 6. 本地 OpenChamber Desktop 连接 Pod

### 6.1 连接方式

目标形态：本地 Desktop 作为客户端，连接 Pod 内 OpenChamber Server。

推荐流程：

1. 部署 Pod 并确认 OpenChamber 端口 ready。
2. 本地建立网络通道：
   - `kubectl port-forward svc/comfyui-openchamber-dev 4096:4096`（最简单）；或
   - 内网域名 `https://openchamber-dev.internal.example.com`。
3. 在 OpenChamber Desktop 新增远程连接/服务器地址：
   - URL：`http://127.0.0.1:4096`（port-forward）或内网 HTTPS 地址。
   - 认证：按 OpenChamber 实际机制配置 token/账号/SSO（实施时确认）。
4. 连接后选择 `/workspace` 作为工作目录，会话在 Pod 内执行命令与工具。

### 6.2 网络与认证注意事项

- Desktop 到 Pod 的通道必须经过身份认证（至少 VPN/内网 + OpenChamber 登录/token）。
- 若使用 port-forward，认证仍由 OpenChamber 自身负责；port-forward 只解决可达性。
- 不要把 OpenChamber 当匿名反向代理暴露；它具备执行工具能力。

---

## 7. Skills / MCP 组合（ComfyUI 工作流设计-修改-验证）

### 7.1 设计原则

- **文件操作优先**：workflow JSON、bundle 文件、脚本直接在 `/workspace` 修改（git 可追踪）。
- **ComfyUI API 用 MCP/脚本封装**：对象信息、队列提交、历史查询、上传输入、下载输出。
- **浏览器用于 UI 级验证**：节点加载、参数面板、人工拖拽确认、截图留证。
- **Worker API 用于产品化执行验证**：验证“bundle + 模型 + 执行 + 回调”链路。

### 7.2 建议内置 Skills

| Skill | 作用 | 典型触发 |
|---|---|---|
| `comfyui-workflow-dev`（新增） | 设计/修改 workflow：定位节点、改参数、整理 bundle（workflow/schema/models/resources） | “修改这个工作流”“加一个参数” |
| `comfyui-workflow-verify`（新增） | 验证：校验 JSON、提交 prompt、轮询 history、检查输出 | “跑一遍验证”“看有没有报错” |
| `lark-openapi-explorer`（已有，可选） | 当需要查外部 API/集成时兜底 | 外部系统集成 |
| `openchamber`/会话管理（内置能力） | 多会话/子任务分发 | 并行验证多个 workflow |

`comfyui-workflow-dev` skill（计划内容）应包含：

- workflow bundle 结构约定（对齐 `products/workflow-worker/workflow-bundles/`）。
- 节点修改规则：优先改 `workflow.json` / API prompt JSON；UI JSON 仅作参考。
- 模型引用规则：只写标准模型相对路径/文件名，不写机器绝对路径（对齐 WD261202 约束）。
- 改动后必须更新 `schema.json` / `params.json` / `models.json` / `resources.json`。

`comfyui-workflow-verify` skill（计划内容）应包含：

- 静态检查：JSON schema、必填字段、模型文件是否存在。
- 运行检查：提交到 ComfyUI `/prompt`，轮询 `/history/{prompt_id}`。
- 产物检查：输出文件存在、尺寸/时长/帧数基本元信息。
- 失败归因：缺模型、缺节点、OOM、参数类型错误。

### 7.3 建议 MCP 配置

在 OpenChamber/OpenCode 配置中注册 MCP（示例，实施时按实际 MCP server 选择）：

```jsonc
{
  "mcp": {
    "comfyui": {
      "type": "local-or-remote",
      "command": "uvx",
      "args": ["<comfyui-mcp-server>", "--base-url", "http://127.0.0.1:8188"],
      "env": {
        "COMFYUI_BASE_URL": "http://127.0.0.1:8188"
      }
    },
    "filesystem": {
      "type": "builtin-or-local",
      "root": "/workspace"
    }
  }
}
```

ComfyUI MCP 最小能力集（必须覆盖）：

| 能力 | 对应 ComfyUI API / 操作 | 用途 |
|---|---|---|
| `get_system_stats` | `GET /system_stats` | 健康检查/显存 |
| `get_object_info` | `GET /object_info` | 查节点输入输出、校验 workflow 节点是否存在 |
| `upload_image` | `POST /upload/image` | 上传输入图 |
| `queue_prompt` | `POST /prompt` | 提交 workflow |
| `get_history` | `GET /history/{prompt_id}` | 查询执行结果 |
| `get_queue` | `GET /queue` | 查看排队/运行中任务 |
| `interrupt` | `POST /interrupt` | 中断坏任务 |

> 若暂时没有现成 ComfyUI MCP，也可先用 skill + `curl`/Python 脚本封装同等能力；MCP 化的价值是工具契约稳定、便于 Agent 复用。

### 7.4 工作流开发/验证闭环

```text
用户/Agent 在 OpenChamber 发起需求
  -> 读取/定位 workflow bundle（/workspace 或 /opt/worker/workflow-bundles）
  -> 修改 workflow.json + schema/params/models/resources
  -> 静态校验（JSON、节点存在性、模型路径）
  -> 提交 ComfyUI 执行（MCP 或 /prompt）
  -> 轮询 history，收集输出/错误
  -> 必要时打开 ComfyUI UI 人工复核
  -> 通过后提交 git / 同步 bundle
```

---

## 8. 在 OpenChamber 浏览器中打开 ComfyUI UI

### 8.1 推荐方式（Pod 内本地地址）

因为 OpenChamber Server 与 ComfyUI 在同一个 Pod：

- ComfyUI 监听：`127.0.0.1:8188`
- OpenChamber 浏览器打开：`http://127.0.0.1:8188`

优点：

- 不依赖公网暴露。
- 不需要额外域名/TLS。
- Agent 浏览器验证与人工查看路径一致。

### 8.2 人工本地访问方式

开发者本机需要直接打开 ComfyUI 时：

```bash
kubectl port-forward svc/comfyui-openchamber-dev 8188:8188 4096:4096
```

然后本地浏览器访问：

- OpenChamber：`http://127.0.0.1:4096`
- ComfyUI：`http://127.0.0.1:8188`

### 8.3 Agent 浏览器验证用例

可作为验收脚本/手工清单：

1. 打开 `http://127.0.0.1:8188`，确认 ComfyUI 页面加载。
2. 确认自定义节点已加载（无 missing nodes）。
3. 加载目标 workflow（或通过 API 提交后在 UI 观察队列）。
4. 触发执行后检查 queue/history 状态。
5. 在输出目录/预览节点确认产物生成。
6. 失败时抓取 ComfyUI 控制台错误、节点报错、模型缺失信息。

---

## 9. 安全与权限

- **网络**：ComfyUI/Worker 默认仅 ClusterIP 或 localhost；OpenChamber 通过认证后暴露。
- **认证**：OpenChamber 必须启用登录/token；K8s Ingress 侧可叠加 SSO/IP 白名单。
- **密钥**：HF/ModelScope/OSS 凭据放 Secret；禁止写入 Dockerfile、git、workflow JSON。
- **最小权限**：Pod ServiceAccount 仅授予必要对象存储访问权限；不要挂载集群管理员凭据。
- **审计**：保留 OpenChamber 会话日志、Worker job 日志、ComfyUI 执行记录。
- **目录隔离**：`/workspace` 为开发目录；模型/输出/缓存用独立 PVC，避免误删。

---

## 10. 实施步骤（后续编码任务拆分）

1. **镜像骨架**：新增 `products/workflow-worker-openchamber-dev/`（Dockerfile、s6 service 定义、README、.env.example）。
2. **进程编排（s6-overlay）**：用 s6-rc 定义 `init-dirs/init-opencode/comfyui/wait-comfyui/worker/openchamber` 服务，支持 `dev/worker/serve/openchamber` 模式（环境变量控制），复用 workflow-worker 的 ComfyUI ready/wait 逻辑。
3. **OpenChamber 安装**：pin 版本并固化启动命令、数据目录、健康检查。
4. **skills 打包**：加入 `comfyui-workflow-dev` / `comfyui-workflow-verify`（或先放 `/opt/openchamber/skills`）。
5. **MCP 配置模板**：提供 ComfyUI MCP 示例配置与无 MCP 的 curl fallback。
6. **K8s 样例**：新增 `compose/` 或 `docs/` 部署样例（Deployment/Service/PVC/Secret）。
7. **catalog 注册**：在 `catalog.yaml` 增加新产品条目与运行命令。
8. **验收**：按下节清单验证 Desktop 连接、workflow 编辑、ComfyUI 执行、浏览器打开。

---

## 11. 验收清单

- [ ] 镜像可构建并启动，OpenChamber 端口 ready。
- [ ] Pod 内 ComfyUI `/system_stats` 正常。
- [ ] 本地 Desktop 可通过 port-forward/内网地址连接 Pod 内 OpenChamber。
- [ ] 会话可在 `/workspace` 读写 workflow/bundle 文件。
- [ ] Agent 可调用 ComfyUI API（或 MCP）完成 `object_info` 查询、prompt 提交、history 查询。
- [ ] OpenChamber 浏览器可打开 `http://127.0.0.1:8188` 并看到 ComfyUI UI。
- [ ] 至少一个 WD261202 A 类 workflow 完成“修改参数 -> 执行 -> 产物确认”闭环。
- [ ] 模型缺失时可通过既有模型加载机制下载/挂载，不需要重建镜像。
- [ ] 无支付/价格/订单相关配置进入镜像与 workflow bundle。

---

## 12. 风险与待确认项

| 项目 | 风险/不确定点 | 处理建议 |
|---|---|---|
| OpenChamber 发行形态 | 包名、启动命令、健康端点、数据目录需以实际版本确认 | 实施前先在基础容器内验证安装与启动参数，再 pin 版本 |
| OpenChamber Desktop 远程连接协议 | Desktop 的“远程服务器”配置入口/认证方式需确认 | 以 port-forward 到 4096 的最小链路先打通，再加 Ingress/SSO |
| 多进程稳定性 | ComfyUI/Worker/OpenChamber 任一退出会影响体验 | 统一用 s6-overlay 管理；关键服务退出策略明确；日志分文件/分服务 |
| ComfyUI 无鉴权 | 8188 暴露有风险 | 默认仅本地监听；外部访问走 port-forward/认证代理 |
| GPU 资源争用 | 交互编辑与执行任务抢显存 | 开发 Pod 默认单任务；Worker `MAX_CONCURRENT_JOBS=1` |
| 模型体积与冷启动 | 首次下载慢 | PVC 缓存 `/models`、`/var/lib/worker/models`；预热常用模型 |
| WD 节点兼容性 | B 类 workflow 可能依赖额外模型/节点行为差异 | 先验收 A 类，再逐个补 B 类模型 sha256 与 smoke |
| 浏览器验证范围 | Agent 浏览器能确认页面/基本交互，但视觉质量仍需人工抽检 | 自动验证负责“能跑通”，人工负责“效果好不好” |

---

## 13. 结论

本方案不新造执行系统，而是在现有 `workflow-worker(-wd261202)` 执行镜像之上叠加 **OpenChamber 开发工作台层**：

- **执行层**继续复用 ComfyUI + Worker + 模型/Bundle 动态加载。
- **开发层**由 OpenChamber 提供远程会话、工具调用、浏览器验证入口。
- **连接层**用 K8s Service + port-forward/内网入口让本地 Desktop 安全接入。
- **能力层**通过 skills/MCP 把“改 workflow -> 调 ComfyUI -> 看 UI/产物 -> 复核”串成闭环。

该方案满足“一个镜像开发、Pod 内运行、Desktop 远程连接、ComfyUI 可视化验证”的目标，同时保持与现有动态工作流产品化架构一致。