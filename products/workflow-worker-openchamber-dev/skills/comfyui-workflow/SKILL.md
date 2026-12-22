---
name: comfyui-workflow
description: Edit and run ComfyUI workflows on the local ComfyUI instance (127.0.0.1:8188). Use when the user asks to modify a ComfyUI workflow JSON, change prompts/text inputs, connect/disconnect nodes, add/remove nodes, inspect node schemas, queue prompts, or debug workflow execution. Supports API-format workflow editing (the format accepted by POST /prompt).
---

# ComfyUI Workflow Editing (Local)

Use this skill when editing/running ComfyUI workflows in this Pod/container.

## Local endpoints

- ComfyUI Web UI: `http://127.0.0.1:8188` (open in browser for visual check)
- API base: `http://127.0.0.1:8188`
- Health: `GET /system_stats`
- Node schemas: `GET /object_info` (all) or `GET /object_info/<NodeClass>`
- Queue: `GET /queue`
- Submit: `POST /prompt` with JSON `{"prompt": <api-workflow>, "client_id": "<uuid>"}`
- History: `GET /history/<prompt_id>`
- Interrupt: `POST /interrupt`
- Upload image: `POST /upload/image` (multipart form: `image`, optional `subfolder`, `type=input`)
- View output/input: `GET /view?filename=...&subfolder=...&type=output|input|temp`

Prefer `curl`/`python` for API calls; prefer editing workflow JSON files in `/workspace` for traceability.

## Workflow formats (important)

ComfyUI has two JSON shapes:

1. **UI/workflow format** (saved by "Save"): contains `nodes`, `links`, `groups`, layout. Good for loading in UI.
2. **API prompt format** (saved by "Save (API Format)", accepted by `/prompt`): object keyed by node id:
   ```json
   {
     "3": {"class_type": "KSampler", "inputs": {"seed": 1, "model": ["4", 0], ...}},
     "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "x.safetensors"}}
   }
   ```
   A connection is represented as `[<source_node_id>, <output_index>]` inside an input.

For agent editing, prefer **API format** when the goal is execution/automation. When the user needs UI layout edits, also update/provide UI format if available. If only UI format exists, load it in ComfyUI UI and re-export API format, or convert carefully.

## Editing recipes

### 1) Change prompt/text

Find the text node (common class types: `CLIPTextEncode`, `CLIPTextEncodeSDXL`, `WanTextEncode`, etc.). Then set its text input.

```bash
python - <<'PY'
import json
p='workflow_api.json'
wf=json.load(open(p))
# example: node "6" is positive prompt
wf['6']['inputs']['text'] = 'a cinematic cat astronaut, 35mm photo'
json.dump(wf, open(p,'w'), ensure_ascii=False, indent=2)
print('ok')
PY
```

To discover candidate nodes:
```bash
python - <<'PY'
import json
wf=json.load(open('workflow_api.json'))
for nid,n in wf.items():
    ins=n.get('inputs',{})
    for k,v in ins.items():
        if isinstance(v,str) and k in ('text','prompt','positive','negative') and len(v) < 500:
            print(nid, n.get('class_type'), k, '=>', repr(v)[:120])
PY
```

### 2) Change a connection ("连接线")

In API format, an input connection is `[source_node_id, output_index]`.

```python
# connect node 3 input "model" to node 4 output 0
wf['3']['inputs']['model'] = ['4', 0]
# disconnect: replace with a literal value if schema allows, or remove input
# del wf['3']['inputs']['model']
```

Inspect node schema before connecting:
```bash
curl -s http://127.0.0.1:8188/object_info/KSampler | python -m json.tool | less
```
Check required inputs and their types; output index is the position in node's output list.

### 3) Add a node

Pick a new unique string id. Add node with required inputs.

```python
wf['99'] = {
  "class_type": "Note",
  "inputs": {"text": "debug note"}
}
```

For real nodes, copy required input names/defaults from `/object_info/<class_type>`.

### 4) Remove a node

Delete the node entry, then remove any references to it.
```python
del wf['99']
for nid,n in wf.items():
    for k,v in list(n.get('inputs',{}).items()):
        if isinstance(v,list) and len(v)==2 and str(v[0])=='99':
            # replace with default or remove; depends on schema
            del n['inputs'][k]
```

### 5) Validate before run

```bash
python - <<'PY'
import json, urllib.request
wf=json.load(open('workflow_api.json'))
obj=json.loads(urllib.request.urlopen('http://127.0.0.1:8188/object_info').read())
missing=[]
for nid,n in wf.items():
    ct=n.get('class_type')
    if ct not in obj:
        missing.append((nid,ct))
print('missing classes:', missing)
print('nodes:', len(wf))
PY
```

### 6) Submit and wait

```bash
python - <<'PY'
import json, time, uuid, urllib.request
wf=json.load(open('workflow_api.json'))
payload=json.dumps({'prompt':wf,'client_id':str(uuid.uuid4())}).encode()
req=urllib.request.Request('http://127.0.0.1:8188/prompt', data=payload, headers={'Content-Type':'application/json'})
resp=json.loads(urllib.request.urlopen(req).read())
prompt_id=resp['prompt_id']
print('prompt_id=', prompt_id)
while True:
    h=json.loads(urllib.request.urlopen(f'http://127.0.0.1:8188/history/{prompt_id}').read())
    item=h.get(prompt_id)
    if item and item.get('outputs'):
        print('done')
        print(json.dumps(item.get('status'), ensure_ascii=False))
        for nid,out in item['outputs'].items():
            for k,v in out.items():
                if isinstance(v,list):
                    for vv in v:
                        if isinstance(vv,dict) and 'filename' in vv:
                            print('output', nid, k, vv.get('subfolder',''), vv['filename'])
        break
    if item and item.get('status',{}).get('status_str')=='error':
        print(json.dumps(item, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    time.sleep(2)
PY
```

## Safety / conventions

- Always back up workflow JSON before editing (`cp foo.json foo.json.bak`).
- Use standard model filenames/relative model paths; do not hardcode machine-specific absolute paths.
- Do not put secrets in workflow files.
- After editing, validate node classes against `/object_info` before queueing.
- For visual confirmation, open `http://127.0.0.1:8188` in OpenChamber browser and load the workflow.
- Model weights live under `/models` (mounted/cache); missing models should be downloaded/mounted, not baked into image.

## One-sentence build + publish (recommended)

Use this when the user says "打包/发布这个工作流" and gives `workflow_id` (+ optional version/title).
Publishing is **CLI/skills only** for now (no OpenChamber panel publish UI). gpurun console already supports manual upload/publish; prefer CLI for automation.

### Step 1 — Plan (no write)

```bash
python /workspace/ai-images/products/workflow-worker/tools/release_workflow.py \
  --workflow-json /workspace/myflow.api.json \
  --workflow-id my-flow --version 1.0.0 \
  --output-root ${WORKFLOW_BUNDLE_LOCAL_DIR:-/workspace/ai-images/products/workflow-worker/workflow-bundles}
```

PLAN reports confirmations. Exit `2` = confirmation/blocking items exist. Exit `0` = clear.
Blocking items (must fix before remote publish): missing model `sha256/size_bytes/source/target`, custom_nodes `TODO/unconfirmed/verify`.

- If clear: can apply with `--apply-if-clear` or `--yes`.
- If not clear: show items to user, fix/confirm, re-run plan, then apply.

### Step 2 — Apply local bundle + index (after confirmation)

```bash
python /workspace/ai-images/products/workflow-worker/tools/release_workflow.py \
  --workflow-json /workspace/myflow.api.json \
  --workflow-id my-flow --version 1.0.0 \
  --output-root ${WORKFLOW_BUNDLE_LOCAL_DIR:-/workspace/ai-images/products/workflow-worker/workflow-bundles} \
  --yes
```

Generates `workflow.json/params.json/schema.json/models.json/resources.json/custom_nodes.json/bundle.json/README.md` and updates `index.json`.

### Step 3 — Upload/register/publish to gpurun (optional but needed for real reuse)

```bash
python /workspace/ai-images/products/workflow-worker/tools/register_bundle.py \
  --gpurun-base-url $GPURUN_BASE_URL \
  --token $WORKFLOW_WORKER_CREDENTIAL \
  --bundle-dir ${WORKFLOW_BUNDLE_LOCAL_DIR:-/workspace/ai-images/products/workflow-worker/workflow-bundles}/<slug>/1.0.0 \
  --upload --publish
```

`register_bundle.py` validates model sha256/size/source/target and unresolved custom_nodes before upload/register (use `--allow-unconfirmed` only for non-production debugging).

Rules:
- Do not publish bundles with missing model sha256/size_bytes/sources/target.
- Do not publish bundles with custom_nodes status `TODO/unconfirmed/verify`.
- `models=[]` is allowed only for workflows that truly need no model files.
- `bundle_dir`/version overwrite requires explicit confirmation.

### Low-level packaging (no confirmation report)

```bash
python /workspace/ai-images/products/workflow-worker/tools/package_bundle.py \
  --workflow-json /workspace/myflow.api.json \
  --workflow-id my-flow --version 1.0.0 \
  --output-root /workspace/ai-images/products/workflow-worker/workflow-bundles
```

Worker internal API (when running): `POST /internal/workflows/package`.

## Troubleshooting

- Missing node/class: custom node not installed/loaded; check container logs and `/opt/ComfyUI/custom_nodes`.
- Missing model: check `/models/*` and workflow model filename.
- OOM: reduce resolution/frames/batch; check GPU.
- Bad connection type: inspect `/object_info` input/output types.
