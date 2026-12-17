import os
import json
import cv2
import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont

from .mr_face_match import _engine, _to_bgr

try:
    import folder_paths
    _MODELS_DIR = folder_paths.models_dir
except Exception:
    _MODELS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")

_HERE = os.path.dirname(os.path.abspath(__file__))
_CUSTOM = os.path.dirname(_HERE)
FONT_CAND = [
    os.path.join(_MODELS_DIR, "fonts", "wqy-zenhei.ttf"),
    os.path.join(_CUSTOM, "ComfyUI_essentials", "fonts", "wqy-zenhei.ttf"),
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]
FONT_PATH = next((p for p in FONT_CAND if os.path.isfile(p)), FONT_CAND[0])
_FONT_CACHE = {}

_PALETTE = [(60, 200, 60), (230, 150, 40), (40, 140, 240), (200, 90, 200),
            (220, 220, 40), (150, 60, 220), (40, 200, 200), (120, 120, 255)]


def _font(size):
    if size not in _FONT_CACHE:
        try:
            _FONT_CACHE[size] = ImageFont.truetype(FONT_PATH, size)
        except Exception:
            _FONT_CACHE[size] = ImageFont.load_default()
    return _FONT_CACHE[size]


def cn_text(bgr, items):
    """items = [(text, (x, y), color_bgr, size)] —— 用 PIL 画中文，cv2 画不了"""
    if not items:
        return bgr
    img = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    for text, (x, y), color, size in items:
        rgb = (int(color[2]), int(color[1]), int(color[0]))
        d.text((int(x), int(y)), str(text), font=_font(size), fill=rgb,
               stroke_width=2, stroke_fill=(0, 0, 0))
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def dump_report(prefix, text):
    try:
        import folder_paths
        root = folder_paths.get_output_directory()
        full = os.path.join(root, prefix + ".json")
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if os.path.exists(full):          # 不覆盖前一次，带序号留档
            i = 1
            while os.path.exists(os.path.join(root, "%s_%03d.json" % (prefix, i))):
                i += 1
            full = os.path.join(root, "%s_%03d.json" % (prefix, i))
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)
        return full
    except Exception:
        return None


def _split_names(s):
    for ch in ("，", "、", ";", "|"):
        s = s.replace(ch, ",")
    return [x.strip() for x in s.split(",") if x.strip()]


def _detect_all(eng, bgr, min_score=0.60, max_area_ratio=0.45):
    h, w = bgr.shape[:2]
    eng.ensure_det(w, h)
    _, faces = eng.det.detect(bgr)
    if faces is None or len(faces) == 0:
        return []
    out = []
    for f in np.asarray(faces, dtype=np.float32):
        sc = float(f[14])
        x, y, fw, fh = [float(v) for v in f[0:4]]
        if sc < min_score or fw <= 1 or fh <= 1:
            continue
        ar = fw / fh
        # 竖版特写常把脸裁得又窄又长（实测顾言脸 ar=0.36），下限必须放到 0.30，否则整张参考图判废
        if ar < 0.30 or ar > 2.2:
            continue
        if (fw * fh) / (w * h) > max_area_ratio:
            continue
        pts = f[4:14].reshape(5, 2).astype(np.float32)
        out.append({"box": [float(v) for v in f[0:4]], "pts": pts, "score": sc})
    out.sort(key=lambda d: d["box"][0])
    return out


class MRFaceMatchMulti:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "images": ("IMAGE",),
            "reference": ("IMAGE",),
            "names": ("STRING", {"default": "顾言,林夏", "multiline": False}),
            "threshold": ("FLOAT", {"default": 0.45, "min": 0.05, "max": 0.95, "step": 0.01}),
            "max_frames": ("INT", {"default": 0, "min": 0, "max": 9999}),
            "draw_preview": ("BOOLEAN", {"default": True}),
            "report_prefix": ("STRING", {"default": "mr_qa/multi_report"}),
        }}

    RETURN_TYPES = ("IMAGE", "STRING")
    RETURN_NAMES = ("preview", "report")
    FUNCTION = "run"
    CATEGORY = "mr/face"
    DESCRIPTION = "盟航·多角色同框比脸：一张参考图对一个角色，逐帧识别画面里每张脸是谁"

    def run(self, images, reference, names, threshold, max_frames, draw_preview, report_prefix="mr_qa/multi_report"):
        eng = _engine()
        want = _split_names(names)
        refs = _to_bgr(reference)
        if len(refs) != len(want):
            msg = json.dumps({"ok": False, "error": "参考图张数(%d)与角色名个数(%d)不一致，一张参考图对一个角色"
                                                      % (len(refs), len(want))}, ensure_ascii=False)
            return (images, msg)

        roles, role_vecs, ref_report = [], [], []
        for idx, r in enumerate(refs):
            # 参考图多是脸特写，面积占比必然大，必须放宽过滤，否则会把整张参考图判废
            faces = _detect_all(eng, r, min_score=0.50, max_area_ratio=1.50)
            if not faces:
                ref_report.append({"name": want[idx], "ok": False, "reason": "参考图没检测到人脸"})
                continue
            f = max(faces, key=lambda d: d["box"][2] * d["box"][3])
            v = eng.embed(r, f["pts"])
            if v is None:
                ref_report.append({"name": want[idx], "ok": False, "reason": "特征提取失败"})
                continue
            roles.append(want[idx])
            role_vecs.append(v)
            ref_report.append({"name": want[idx], "ok": True, "score": round(f["score"], 3)})

        if not role_vecs:
            return (images, json.dumps({"ok": False, "error": "所有参考图都提不出特征",
                                        "refs": ref_report}, ensure_ascii=False))

        frames = _to_bgr(images)
        n = len(frames)
        limit = n if max_frames <= 0 else min(n, max_frames)
        mat = np.stack(role_vecs)

        outs, per = [], []
        stats = {r: {"count": 0, "sims": []} for r in roles}
        unknown = 0
        empty = 0
        for i in range(limit):
            bgr = frames[i]
            faces = _detect_all(eng, bgr)
            recs = []
            if not faces:
                empty += 1
            for d in faces:
                v = eng.embed(bgr, d["pts"])
                if v is None:
                    continue
                sims = mat @ v
                k = int(np.argmax(sims))
                sim = float(sims[k])
                role = roles[k] if sim >= threshold else None
                if role is None:
                    unknown += 1
                else:
                    stats[role]["count"] += 1
                    stats[role]["sims"].append(sim)
                recs.append({"role": role or "未识别", "sim": round(sim, 4),
                             "box": [round(x, 1) for x in d["box"]]})

            if draw_preview:
                img = bgr.copy()
                items = []
                for rec in recs:
                    k = roles.index(rec["role"]) if rec["role"] in roles else None
                    color = _PALETTE[(k if k is not None else len(_PALETTE) - 1) % len(_PALETTE)]
                    x, y, w_, h_ = [int(v) for v in rec["box"]]
                    cv2.rectangle(img, (x, y), (x + w_, y + h_), color, 2)
                    items.append(("%s %.2f" % (rec["role"], rec["sim"]),
                                  (max(2, x), max(2, y - 24)), color, 22))
                items.append(("第%d帧 认出%d张脸" % (i + 1, len(recs)), (10, 8), (30, 30, 30), 22))
                outs.append(cv2.cvtColor(cn_text(img, items), cv2.COLOR_BGR2RGB))

            per.append({"i": i, "faces": recs})

        if draw_preview and outs:
            preview = torch.from_numpy(np.stack(outs).astype(np.float32) / 255.0)
        else:
            preview = images

        summ = {}
        for r in roles:
            s = stats[r]["sims"]
            summ[r] = {"count": stats[r]["count"],
                       "avg": round(float(np.mean(s)), 4) if s else 0.0,
                       "min": round(float(np.min(s)), 4) if s else 0.0}
        report = {
            "ok": True,
            "roles": roles,
            "threshold": threshold,
            "frames": limit,
            "reference": ref_report,
            "role_stats": summ,
            "unknown_faces": unknown,
            "frames_without_face": empty,
            "verdict": "PASS" if (unknown == 0 and empty == 0) else "CHECK",
            "per_frame": per,
        }
        txt = json.dumps(report, ensure_ascii=False)
        saved = dump_report(report_prefix, txt)
        if saved:
            report["report_file"] = saved
        return (preview, txt)


NODE_CLASS_MAPPINGS = {"MRFaceMatchMulti": MRFaceMatchMulti}
NODE_DISPLAY_NAME_MAPPINGS = {"MRFaceMatchMulti": "盟航·多角色同框比脸"}
