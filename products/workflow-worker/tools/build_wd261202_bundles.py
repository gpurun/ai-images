#!/usr/bin/env python3
"""Convert WD261202 wd_backup_pack workflows into workflow-worker bundle format."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

MODEL_SOURCES: dict[str, dict[str, Any]] = {
    "qwen_image_fp8_e4m3fn.safetensors": {
        "target": "diffusion_models/qwen_image_fp8_e4m3fn.safetensors",
        "sources": {
            "modelscope": {"repo_id": "Comfy-Org/Qwen-Image_ComfyUI", "path": "split_files/diffusion_models/qwen_image_fp8_e4m3fn.safetensors", "revision": "master"},
            "hf": {"repo_id": "Comfy-Org/Qwen-Image_ComfyUI", "path": "split_files/diffusion_models/qwen_image_fp8_e4m3fn.safetensors", "revision": "main"},
        },
    },
    "qwen_image_edit_2511_fp8mixed.safetensors": {
        "target": "diffusion_models/qwen_image_edit_2511_fp8mixed.safetensors",
        "sources": {
            "modelscope": {"repo_id": "Comfy-Org/Qwen-Image-Edit_ComfyUI", "path": "split_files/diffusion_models/qwen_image_edit_2511_fp8mixed.safetensors", "revision": "master"},
            "hf": {"repo_id": "Comfy-Org/Qwen-Image-Edit_ComfyUI", "path": "split_files/diffusion_models/qwen_image_edit_2511_fp8mixed.safetensors", "revision": "main"},
        },
    },
    "qwen_2.5_vl_7b_fp8_scaled.safetensors": {
        "target": "text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors",
        "sources": {
            "modelscope": {"repo_id": "Comfy-Org/Qwen-Image_ComfyUI", "path": "split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors", "revision": "master"},
            "hf": {"repo_id": "Comfy-Org/Qwen-Image_ComfyUI", "path": "split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors", "revision": "main"},
        },
    },
    "qwen_image_vae.safetensors": {
        "target": "vae/qwen_image_vae.safetensors",
        "sources": {
            "modelscope": {"repo_id": "Comfy-Org/Qwen-Image_ComfyUI", "path": "split_files/vae/qwen_image_vae.safetensors", "revision": "master"},
            "hf": {"repo_id": "Comfy-Org/Qwen-Image_ComfyUI", "path": "split_files/vae/qwen_image_vae.safetensors", "revision": "main"},
        },
    },
    "flux-2-klein-9b-fp8.safetensors": {
        "target": "diffusion_models/flux-2-klein-9b-fp8.safetensors",
        "sources": {"hf": {"repo_id": "black-forest-labs/FLUX.2-klein-9b-fp8", "path": "flux-2-klein-9b-fp8.safetensors", "revision": "main"}},
        "notes": "Public HF source; sha256 not pinned (gated/large). Verify before production.",
    },
    "qwen_3_8b_fp8mixed.safetensors": {
        "target": "text_encoders/qwen_3_8b_fp8mixed.safetensors",
        "sources": {"hf": {"repo_id": "Comfy-Org/flux2-klein-9B-ComfyUI", "path": "split_files/text_encoders/qwen_3_8b_fp8mixed.safetensors", "revision": "main"}},
        "notes": "Public Comfy-Org split file; sha256 not pinned. Verify before production.",
    },
    "flux2-vae.safetensors": {
        "target": "vae/flux2-vae.safetensors",
        "sources": {"hf": {"repo_id": "Comfy-Org/flux2-dev", "path": "split_files/vae/flux2-vae.safetensors", "revision": "main"}},
        "notes": "Public Comfy-Org split file; sha256 not pinned. Verify before production.",
    },
    "minimax_h3_fl2va_pruned_int8_convrot.safetensors": {
        "target": "diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors",
        "sha256": "e889202c41dafb67b10d67b97f0d8541508036a6090af23425a5c2615d03c47a",
        "size_bytes": 20970379616,
        "sources": {
            "hf": {"repo_id": "Comfy-Org/MiniMax-H3", "path": "diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors", "revision": "main"},
            "modelscope": {"repo_id": "Comfy-Org/MiniMax-H3", "path": "diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors", "revision": "master"},
        },
        "notes": "Verified from HuggingFace Comfy-Org/MiniMax-H3 API (sha256/size).",
    },
    "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors": {
        "target": "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
        "sha256": "35a88d51044231fe332301d7a62aa81e3f2cba62febeb446e2c1e3e0ef76f2c6",
        "size_bytes": 15687142551,
        "sources": {
            "hf": {"repo_id": "Comfy-Org/MiniMax-H3", "path": "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "revision": "main"},
            "modelscope": {"repo_id": "Comfy-Org/MiniMax-H3", "path": "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "revision": "master"},
        },
        "notes": "Verified from HuggingFace Comfy-Org/MiniMax-H3 API (sha256/size).",
    },
    "minimax_h3_video_vae_fp16.safetensors": {
        "target": "vae/minimax_h3_video_vae_fp16.safetensors",
        "sha256": "7c1f131492e7eddacaac9069a61b81bdd39de5cc96561e677c5eab1cdce5e522",
        "size_bytes": 5207808496,
        "sources": {
            "hf": {"repo_id": "Comfy-Org/MiniMax-H3", "path": "vae/minimax_h3_video_vae_fp16.safetensors", "revision": "main"},
            "modelscope": {"repo_id": "Comfy-Org/MiniMax-H3", "path": "vae/minimax_h3_video_vae_fp16.safetensors", "revision": "master"},
        },
        "notes": "Verified from HuggingFace Comfy-Org/MiniMax-H3 API (sha256/size).",
    },
    "minimax_h3_audio_vae_fp32.safetensors": {
        "target": "vae/minimax_h3_audio_vae_fp32.safetensors",
        "sha256": "8e505d95dd1561d47abd43d4238fd40d9bb1ae9e147ed0a4cba778d76ae4db48",
        "size_bytes": 605254808,
        "sources": {
            "hf": {"repo_id": "Comfy-Org/MiniMax-H3", "path": "vae/minimax_h3_audio_vae_fp32.safetensors", "revision": "main"},
            "modelscope": {"repo_id": "Comfy-Org/MiniMax-H3", "path": "vae/minimax_h3_audio_vae_fp32.safetensors", "revision": "master"},
        },
        "notes": "Verified from HuggingFace Comfy-Org/MiniMax-H3 API (sha256/size).",
    },
    "4x-UltraSharp.pth": {
        "target": "upscale_models/4x-UltraSharp.pth",
        "sources": {"hf": {"repo_id": "Kim2091/UltraSharp", "path": "4x-UltraSharp.pth", "revision": "main"}},
        "notes": "Public HF source; sha256 not pinned. Verify before production.",
    },
}

MODEL_KEYS = ("unet_name", "clip_name", "vae_name", "lora_name", "ckpt_name", "model_name", "upscale_model", "audio_model")
MODEL_EXTS = (".safetensors", ".pth", ".pt", ".onnx", ".ckpt", ".bin")


def _normalize_path_value(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    replacements = {
        "/root/ComfyUI2/input/": "",
        "/root/ComfyUI/output/video/": "",
        "/root/ComfyUI/output/": "",
        "/root/ComfyUI/input/": "",
        "/root/qwenimg/ComfyUI/input/": "",
    }
    for old, rep in replacements.items():
        if value.startswith(old):
            return rep + value[len(old):]
    return value


def normalize_workflow(obj: dict[str, Any]) -> dict[str, Any]:
    out = json.loads(json.dumps(obj, ensure_ascii=False))
    for node in out.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        for k, v in list(inputs.items()):
            inputs[k] = _normalize_path_value(v)
    return out


def load_workflow(path: Path) -> dict[str, Any]:
    return normalize_workflow(json.loads(path.read_text(encoding="utf-8")))

CLASSIFICATION = {
    "V7WF_15_出图_QwenImage": "A",
    "WD261202_贴脸验证工作流": "A",
}

BUNDLE_SLUGS = {
    "_legacy_V7WF_01_出图_Flux2_9B": "flux2-klein-9b-txt2img-legacy",
    "_legacy_V7WF_02_锁脸_Flux2_9B": "flux2-klein-9b-face-lock-legacy",
    "V7WF_01_出图_Flux2_9B": "flux2-klein-9b-txt2img",
    "V7WF_02_锁脸_Flux2_9B": "flux2-klein-9b-face-lock",
    "V7WF_03_出片_H3": "minimax-h3-ref-to-video",
    "V7WF_04_对口型_H3": "minimax-h3-lipsync",
    "V7WF_05_超分_4x": "video-upscale-4x",
    "V7WF_06_首尾帧_H3": "minimax-h3-first-last-frame",
    "V7WF_07_比脸质检": "face-match-video-qc",
    "V7WF_09_台词配音_Qwen3TTS": "qwen3-tts-custom-voice",
    "V7WF_11_穿帮检测": "shot-check-qc",
    "V7WF_12_多角色比脸": "multi-face-match-qc",
    "V7WF_13_清晰度质检": "sharpness-qc",
    "V7WF_15_出图_QwenImage": "qwen-image-txt2img",
    "WD261202_Edit2511验证工作流": "qwen-image-edit-2511-validate",
    "WD261202_贴脸验证工作流": "paste-face-validate",
}

NODE_PACKAGE_HINTS = {
    "VHS_": "ComfyUI-VideoHelperSuite",
    "MiniMaxH3": "comfyui-minimax-h3-audio-T8",
    "MR": "ComfyUI-MRV7QA",
    "FB_Qwen3TTS": "ComfyUI-Qwen3-TTS",
    "SaveAudio": "ComfyUI built-in/audio nodes (verify)",
}


def collect_models(workflow: Any) -> list[str]:
    found: list[str] = []
    def walk(x: Any) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                if k in MODEL_KEYS and isinstance(v, str) and any(v.endswith(ext) for ext in MODEL_EXTS):
                    found.append(v)
                walk(v)
        elif isinstance(x, list):
            for i in x:
                walk(i)
    walk(workflow)
    out: list[str] = []
    seen: set[str] = set()
    for name in found:
        if name not in seen:
            seen.add(name)
            out.append(name)
    return out


def collect_class_types(workflow: Any) -> list[str]:
    found: list[str] = []
    def walk(x: Any) -> None:
        if isinstance(x, dict):
            ct = x.get("class_type")
            if isinstance(ct, str):
                found.append(ct)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for i in x:
                walk(i)
    walk(workflow)
    return sorted(set(found))


def infer_custom_nodes(class_types: list[str]) -> list[str]:
    pkgs: set[str] = set()
    for ct in class_types:
        for prefix, pkg in NODE_PACKAGE_HINTS.items():
            if ct.startswith(prefix):
                pkgs.add(pkg)
        if ct == "ComfyMathExpression":
            pkgs.add("TODO: confirm provider for ComfyMathExpression")
    return sorted(pkgs)


def category_for(workflow_id: str) -> tuple[str, str, int]:
    if "H3" in workflow_id or "出片" in workflow_id or "对口型" in workflow_id:
        return "video-h3", "24GB+", 1800
    if "TTS" in workflow_id or "配音" in workflow_id:
        return "audio-tts", "16GB+", 600
    if any(x in workflow_id for x in ("Qwen", "Flux", "出图", "锁脸", "Edit")):
        return "image", "24GB+", 900
    return "utility", "16GB+", 600


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--version", default="1.0.0")
    args = parser.parse_args()

    src = Path(args.src)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    index: list[dict[str, Any]] = []

    for p in sorted(src.glob("*.json")):
        stem = p.stem
        workflow_id = stem[:-4] if stem.endswith(".api") else stem
        workflow = json.loads(p.read_text(encoding="utf-8"))
        models = collect_models(workflow)
        class_types = collect_class_types(workflow)
        custom_nodes = infer_custom_nodes(class_types)
        slug = BUNDLE_SLUGS.get(workflow_id, workflow_id)
        bdir = out / slug / args.version
        bdir.mkdir(parents=True, exist_ok=True)

        (bdir / "workflow.json").write_text(json.dumps(workflow, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        model_specs: list[dict[str, Any]] = []
        for name in models:
            spec: dict[str, Any] = {"name": name, "sha256": None}
            mapped = MODEL_SOURCES.get(name)
            if mapped:
                spec.update({"target": mapped["target"], "sources": mapped["sources"]})
                if "notes" in mapped:
                    spec["notes"] = mapped["notes"]
            else:
                spec.update({"target": f"models/{name}", "sources": {}, "notes": "TODO: map source and target dir"})
            model_specs.append(spec)
        (bdir / "models.json").write_text(json.dumps({"models": model_specs}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        category, gpu, timeout = category_for(workflow_id)
        resources = {
            "workflow_id": workflow_id,
            "version": args.version,
            "source_file": p.name,
            "category": category,
            "gpu": gpu,
            "timeout_seconds": timeout,
            "custom_nodes": custom_nodes,
            "class_types": class_types,
            "notes": "Converted from WD261202; verify model sources/sha256 and runtime compatibility before production.",
        }
        (bdir / "resources.json").write_text(json.dumps(resources, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        schema = {
            "workflow_id": workflow_id,
            "version": args.version,
            "title": workflow_id,
            "description": "Auto-converted from WD261202 backup. Define user-facing inputs before production use.",
            "inputs": [],
            "outputs": [],
        }
        (bdir / "schema.json").write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        cn_manifest = {"schema_version":1,"workflow_id":wf_id,"version":version,"custom_nodes":[({"name":n,"required":True,**({"status":"unconfirmed"} if n.lower().startswith("todo") else {}),**({"status":"verify"} if ("verify" in n.lower() or "built-in" in n.lower()) else {})}) for n in custom_nodes]}
        (bdir / "custom_nodes.json").write_text(json.dumps(cn_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        readme = f"""# {workflow_id}

- Source: `{p.name}`
- Version: `{args.version}`
- Category: `{category}`
- Classification: `{CLASSIFICATION.get(workflow_id, 'B')}`
- Models: {len(model_specs)}

This bundle was auto-converted from `WD261202/wd_backup_pack/workflows/` for the workflow-worker dynamic loading pipeline.
Verify model sources/sha256, input schema, and ComfyUI/node compatibility before production.
"""
        (bdir / "README.md").write_text(readme, encoding="utf-8")

        meta = {
            "workflow_id": workflow_id,
            "version": args.version,
            "workflow_file": "workflow.json",
            "models_file": "models.json",
            "resources_file": "resources.json",
            "schema_file": "schema.json",
            "custom_nodes_file": "custom_nodes.json",
            "readme_file": "README.md",
        }
        (bdir / "bundle.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        item = {
            "workflow_id": workflow_id,
            "version": args.version,
            "category": category,
            "classification": CLASSIFICATION.get(workflow_id, "B"),
            "model_count": len(model_specs),
            "custom_nodes": custom_nodes,
            "slug": slug,
            "path": f"{slug}/{args.version}",
        }
        index.append(item)
        print(f"ok {workflow_id} cls={item['classification']} models={len(model_specs)}")

    (out / "index.json").write_text(json.dumps({"bundles": index}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
