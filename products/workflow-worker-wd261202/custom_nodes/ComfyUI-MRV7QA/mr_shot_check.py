import json
import cv2
import numpy as np
import torch

from .mr_face_match import _engine, _to_bgr
from .mr_face_multi import _detect_all, cn_text, dump_report

_TAG_CN = {"BLUR": "糊", "DARK": "黑场", "BRIGHT": "过曝", "FLASH": "闪帧",
           "NO_FACE": "无脸", "TOO_MANY_FACES": "多脸", "FACE_EDGE": "贴边"}


class MRShotCheck:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "images": ("IMAGE",),
            "blur_thresh": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 500.0, "step": 1.0}),
            "dark_thresh": ("INT", {"default": 22, "min": 0, "max": 255}),
            "bright_thresh": ("INT", {"default": 236, "min": 0, "max": 255}),
            "flash_thresh": ("FLOAT", {"default": 45.0, "min": 1.0, "max": 500.0, "step": 1.0}),
            "max_faces": ("INT", {"default": 3, "min": 0, "max": 40}),
            "expect_face": ("BOOLEAN", {"default": True}),
            "max_frames": ("INT", {"default": 0, "min": 0, "max": 9999}),
            "draw_preview": ("BOOLEAN", {"default": True}),
            "report_prefix": ("STRING", {"default": "mr_qa/shot_report"}),
        }}

    RETURN_TYPES = ("IMAGE", "STRING")
    RETURN_NAMES = ("preview", "report")
    FUNCTION = "run"
    CATEGORY = "mr/qa"
    DESCRIPTION = "盟航·穿帮检测：糊帧、黑场、过曝、闪帧、脸部异常（只报不修）"

    def run(self, images, blur_thresh, dark_thresh, bright_thresh, flash_thresh,
            max_faces, expect_face, max_frames, draw_preview, report_prefix="mr_qa/shot_report"):
        eng = _engine()
        frames = _to_bgr(images)
        n = len(frames)
        limit = n if max_frames <= 0 else min(n, max_frames)

        # 先扫一遍清晰度基线：AI 出片本身偏软，固定阈值会全判糊，改成按全片中位数自适应
        laps = []
        for i in range(limit):
            g = cv2.cvtColor(frames[i], cv2.COLOR_BGR2GRAY)
            laps.append(float(cv2.Laplacian(g, cv2.CV_64F).var()))
        med = float(np.median(laps)) if laps else 0.0
        eff_blur = blur_thresh if blur_thresh > 0 else round(med * 0.45, 1)

        per, counts = [], {"blur": 0, "dark": 0, "bright": 0, "flash": 0,
                           "no_face": 0, "too_many_faces": 0, "face_edge": 0}
        prev_gray = None
        outs = []
        for i in range(limit):
            bgr = frames[i]
            h, w = bgr.shape[:2]
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            tags = []

            lap = laps[i]
            if lap < eff_blur:
                tags.append("BLUR")
                counts["blur"] += 1

            mean = float(gray.mean())
            if mean < dark_thresh:
                tags.append("DARK")
                counts["dark"] += 1
            elif mean > bright_thresh:
                tags.append("BRIGHT")
                counts["bright"] += 1

            if prev_gray is not None:
                d = float(np.abs(prev_gray.astype(np.float32) - gray.astype(np.float32)).mean())
                if d > flash_thresh:
                    tags.append("FLASH")
                    counts["flash"] += 1
            prev_gray = gray

            faces = _detect_all(eng, bgr)
            if expect_face and not faces:
                tags.append("NO_FACE")
                counts["no_face"] += 1
            if len(faces) > max_faces:
                tags.append("TOO_MANY_FACES")
                counts["too_many_faces"] += 1
            edge = 0
            for d in faces:
                x, y, fw, fh = d["box"]
                if x <= 2 or y <= 2 or x + fw >= w - 2 or y + fh >= h - 2:
                    edge += 1
            if edge:
                tags.append("FACE_EDGE")
                counts["face_edge"] += 1

            if draw_preview:
                img = bgr.copy()
                for d in faces:
                    x, y, fw, fh = [int(v) for v in d["box"]]
                    cv2.rectangle(img, (x, y), (x + fw, y + fh), (0, 200, 0), 1)
                txt = "#%d %s" % (i + 1, ("、".join(_TAG_CN.get(t, t) for t in tags) if tags else "正常"))
                items = [(txt, (10, 8), (0, 40, 230) if tags else (30, 140, 30), 24),
                         ("清晰%.0f 亮度%.0f 脸%d" % (lap, mean, len(faces)), (10, 38), (60, 60, 60), 18)]
                outs.append(cv2.cvtColor(cn_text(img, items), cv2.COLOR_BGR2RGB))

            per.append({"i": i, "tags": tags, "lap": round(lap, 1), "mean": round(mean, 1),
                        "faces": len(faces)})

        if draw_preview and outs:
            preview = torch.from_numpy(np.stack(outs).astype(np.float32) / 255.0)
        else:
            preview = images

        bad = [p for p in per if p["tags"]]
        rate = len(bad) / max(1, limit)
        report = {
            "ok": True,
            "frames": limit,
            "blur_baseline_median": round(med, 1),
            "blur_threshold_used": eff_blur,
            "issue_counts": counts,
            "bad_frames": len(bad),
            "bad_rate": round(rate, 4),
            "verdict": "PASS" if not bad else ("CHECK" if rate < 0.15 else "FAIL"),
            "first_bad": bad[:10],
            "per_frame": per,
        }
        txt = json.dumps(report, ensure_ascii=False)
        saved = dump_report(report_prefix, txt)
        if saved:
            report["report_file"] = saved
        return (preview, txt)


NODE_CLASS_MAPPINGS = {"MRShotCheck": MRShotCheck}
NODE_DISPLAY_NAME_MAPPINGS = {"MRShotCheck": "盟航·穿帮检测"}
