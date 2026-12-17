import json
import cv2
import numpy as np
import torch

from .mr_face_match import _engine, _to_bgr
from .mr_face_multi import cn_text, dump_report

# 口径：YuNet 检脸 -> 五点对齐到 112 -> 立方放大到 224 -> Laplacian 方差。
# 用「本片中位数」做参照（不同模型/分辨率出片绝对值差别大，绝对阈值会误判）。
# 标定（2026-11-29，H3 真实样片）：清晰片最低/中位=0.78，含运动模糊片=0.55。
_TPL = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                 [41.5493, 92.3655], [70.7299, 92.2041]], dtype=np.float32)


def _sharp_aligned(bgr, pts):
    m, _ = cv2.estimateAffinePartial2D(pts, _TPL, method=cv2.LMEDS)
    if m is None:
        return None
    crop = cv2.warpAffine(bgr, m, (112, 112), borderValue=0.0)
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    up = cv2.resize(g, (224, 224), interpolation=cv2.INTER_CUBIC)
    return float(cv2.Laplacian(up, cv2.CV_32F).var())


class MRSharpCheck:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "images": ("IMAGE",),
            "blur_ratio": ("FLOAT", {"default": 0.60, "min": 0.20, "max": 0.95, "step": 0.01}),
            "soft_ratio": ("FLOAT", {"default": 0.72, "min": 0.30, "max": 0.99, "step": 0.01}),
            "every": ("INT", {"default": 3, "min": 1, "max": 60}),
            "max_frames": ("INT", {"default": 0, "min": 0, "max": 9999}),
            "draw_preview": ("BOOLEAN", {"default": True}),
            "report_prefix": ("STRING", {"default": "mr_qa/sharp_report"}),
        }}

    RETURN_TYPES = ("IMAGE", "STRING")
    RETURN_NAMES = ("preview", "report")
    FUNCTION = "run"
    CATEGORY = "mr/qa"
    DESCRIPTION = "盟航·清晰度质检：人脸区锐度与全片中位比，抓脸糊/糊帧（只报不修）"

    def run(self, images, blur_ratio, soft_ratio, every, max_frames,
            draw_preview, report_prefix="mr_qa/sharp_report"):
        eng = _engine()
        frames = _to_bgr(images)
        n = len(frames)
        limit = n if max_frames <= 0 else min(n, max_frames)
        step = max(1, int(every))

        per = []
        for i in range(0, limit, step):
            bgr = frames[i]
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            d = eng.detect(bgr)
            s = None
            if d is not None:
                s = _sharp_aligned(bgr, d["pts"])
            per.append({"i": i, "sharp": None if s is None else round(s, 1),
                        "luma": round(float(gray.mean()), 1),
                        "box": None if d is None else [round(v, 1) for v in d["box"]]})

        scored = [p for p in per if p["sharp"] is not None]
        med = float(np.median([p["sharp"] for p in scored])) if scored else 0.0

        outs = []
        bad, soft = [], []
        for k, p in enumerate(scored):
            r = (p["sharp"] / med) if med > 0 else 1.0
            p["ratio"] = round(r, 3)
            if r < blur_ratio:
                p["level"] = "blurry"
                bad.append(p)
            elif r < soft_ratio:
                p["level"] = "soft"
                soft.append(p)
            else:
                p["level"] = "clear"
            if draw_preview:
                bgr = frames[p["i"]].copy()
                if p["box"]:
                    x, y, w_, h_ = [int(v) for v in p["box"]]
                    cv2.rectangle(bgr, (x, y), (x + w_, y + h_), (0, 200, 0), 1)
                cn = {"clear": "清晰", "soft": "偏软", "blurry": "糊"}[p["level"]]
                col = {"clear": (30, 140, 30), "soft": (0, 150, 230), "blurry": (0, 40, 230)}[p["level"]]
                items = [("#%d %s 比%.2f" % (p["i"] + 1, cn, r), (10, 8), col, 24),
                         ("锐度%.1f 中位%.1f 亮%.0f" % (p["sharp"], med, p["luma"]), (10, 38), (60, 60, 60), 18)]
                outs.append(cv2.cvtColor(cn_text(bgr, items), cv2.COLOR_BGR2RGB))

        if draw_preview and outs:
            preview = torch.from_numpy(np.stack(outs).astype(np.float32) / 255.0)
        else:
            preview = images

        verdict = "PASS" if not bad and not soft else ("CHECK" if not bad else "FAIL")
        report = {
            "ok": True,
            "frames_total": n,
            "sampled": len(per),
            "scored": len(scored),
            "frames_no_face": len(per) - len(scored),
            "every": step,
            "basis": "face_aligned_112_to_224",
            "median_sharp": round(med, 1),
            "blur_ratio": blur_ratio,
            "soft_ratio": soft_ratio,
            "min_ratio": min([p["ratio"] for p in scored]) if scored else None,
            "blurry_frames": len(bad),
            "soft_frames": len(soft),
            "first_bad": (bad or soft)[:8],
            "verdict": verdict,
            "per_frame": per,
        }
        txt = json.dumps(report, ensure_ascii=False)
        saved = dump_report(report_prefix, txt)
        if saved:
            report["report_file"] = saved
        return (preview, txt)


NODE_CLASS_MAPPINGS = {"MRSharpCheck": MRSharpCheck}
NODE_DISPLAY_NAME_MAPPINGS = {"MRSharpCheck": "盟航·清晰度质检(脸糊)"}
