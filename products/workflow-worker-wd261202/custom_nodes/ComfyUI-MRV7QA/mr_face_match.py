import os
import json
import cv2
import numpy as np
import torch
import onnxruntime as ort

try:
    import folder_paths
    _MODELS_DIR = folder_paths.models_dir
except Exception:
    _MODELS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")


def _resolve_model(*candidates):
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return candidates[0]


_HERE = os.path.dirname(os.path.abspath(__file__))
_CUSTOM = os.path.dirname(_HERE)
DET_PATH = _resolve_model(
    os.path.join(_MODELS_DIR, "onnx", "yunet.onnx"),
    os.path.join(_MODELS_DIR, "yunet.onnx"),
    os.path.join(_CUSTOM, "..", "models", "yunet.onnx"),
)
REC_PATH = _resolve_model(
    os.path.join(_MODELS_DIR, "insightface", "models", "buffalo_l", "w600k_r50.onnx"),
    os.path.join(_MODELS_DIR, "insightface", "w600k_r50.onnx"),
    os.path.join(_MODELS_DIR, "onnx", "w600k_r50.onnx"),
    os.path.join(_CUSTOM, "..", "models", "insightface", "models", "buffalo_l", "w600k_r50.onnx"),
)
SFACE_PATH = _resolve_model(
    os.path.join(_MODELS_DIR, "onnx", "face_recognition_sface_2021dec.onnx"),
    os.path.join(_MODELS_DIR, "face_recognition_sface_2021dec.onnx"),
    os.path.join(_CUSTOM, "..", "models", "face_recognition_sface_2021dec.onnx"),
)

# ArcFace 112x112 五点模板（insightface 标准）
_TPL = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                 [41.5493, 92.3655], [70.7299, 92.2041]], dtype=np.float32)

_ENGINE = {}


class _Engine:
    def __init__(self, det_path, rec_path):
        self.det_path = det_path
        self.det = None
        self.det_size = None
        self.use_sface = False
        if os.path.isfile(rec_path):
            so = ort.SessionOptions()
            so.intra_op_num_threads = 4
            self.rec = ort.InferenceSession(rec_path, sess_options=so,
                                            providers=["CPUExecutionProvider"])
            self.inp = self.rec.get_inputs()[0].name
        elif os.path.isfile(SFACE_PATH):
            self.rec = cv2.FaceRecognizerSF.create(SFACE_PATH, "")
            self.use_sface = True
        else:
            raise RuntimeError("缺人脸识别模型：buffalo_l 与 SFace 都未找到")

    def ensure_det(self, w, h):
        if self.det is None or self.det_size != (w, h):
            self.det = cv2.FaceDetectorYN.create(self.det_path, "", (w, h), 0.55, 0.3, 5000)
            self.det.setInputSize((w, h))
            self.det_size = (w, h)

    def detect(self, bgr):
        h, w = bgr.shape[:2]
        self.ensure_det(w, h)
        _, faces = self.det.detect(bgr)
        if faces is None or len(faces) == 0:
            return None
        faces = np.asarray(faces, dtype=np.float32)
        bw, bh = float(w), float(h)
        cand = []
        for f in faces:
            sc = float(f[14])
            x, y, fw, fh = [float(v) for v in f[0:4]]
            if sc < 0.60 or fw <= 1 or fh <= 1:
                continue
            ar = fw / fh
            if ar < 0.5 or ar > 1.8:
                continue
            if (fw * fh) / (bw * bh) > 0.45:
                continue
            cand.append((sc * fw * fh, f))
        if cand:
            f = max(cand, key=lambda t: t[0])[1]
        else:
            f = faces[int(np.argmax(faces[:, 14]))]
        box = f[0:4].tolist()
        pts = f[4:14].reshape(5, 2).astype(np.float32)
        return {"box": [float(x) for x in box], "pts": pts, "score": float(f[14])}

    def embed(self, bgr, pts):
        m, _ = cv2.estimateAffinePartial2D(pts, _TPL, method=cv2.LMEDS)
        if m is None:
            return None
        crop = cv2.warpAffine(bgr, m, (112, 112), borderValue=0.0)
        if self.use_sface:
            v = np.asarray(self.rec.feature(crop)).flatten().astype(np.float32)
            n = float(np.linalg.norm(v))
            return v / n if n > 0 else None
        crop = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB).astype(np.float32)
        crop = (crop - 127.5) / 127.5
        blob = np.transpose(crop, (2, 0, 1))[None, ...]
        v = self.rec.run(None, {self.inp: blob.astype(np.float32)})[0][0]
        n = np.linalg.norm(v)
        return v / n if n > 0 else None


def _engine():
    key = (DET_PATH, REC_PATH)
    if key not in _ENGINE:
        _ENGINE[key] = _Engine(DET_PATH, REC_PATH)
    return _ENGINE[key]


def _to_bgr(t):
    a = (t.detach().cpu().numpy() * 255.0).clip(0, 255).astype(np.uint8)
    return [cv2.cvtColor(x, cv2.COLOR_RGB2BGR) for x in a]


class MRFaceMatch:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "images": ("IMAGE",),
            "reference": ("IMAGE",),
            "threshold": ("FLOAT", {"default": 0.38, "min": 0.05, "max": 0.95, "step": 0.01}),
            "max_frames": ("INT", {"default": 0, "min": 0, "max": 9999}),
            "draw_preview": ("BOOLEAN", {"default": True}),
        }}

    RETURN_TYPES = ("IMAGE", "STRING")
    RETURN_NAMES = ("preview", "report")
    FUNCTION = "run"
    CATEGORY = "mr/face"

    def run(self, images, reference, threshold, max_frames, draw_preview):
        eng = _engine()
        refs = _to_bgr(reference)
        ref_vecs = []
        for r in refs:
            d = eng.detect(r)
            if d is None:
                continue
            v = eng.embed(r, d["pts"])
            if v is not None:
                ref_vecs.append(v)
        if not ref_vecs:
            return (images, json.dumps({"ok": False, "error": "参考图里没检测到人脸"}, ensure_ascii=False))

        ref = np.mean(np.stack(ref_vecs), axis=0)
        ref = ref / np.linalg.norm(ref)

        frames = _to_bgr(images)
        n = len(frames)
        limit = n if max_frames <= 0 else min(n, max_frames)

        outs = []
        per = []
        sims = []
        missed = 0
        for i in range(limit):
            bgr = frames[i]
            d = eng.detect(bgr)
            sim = None
            if d is not None:
                v = eng.embed(bgr, d["pts"])
                if v is not None:
                    sim = float(np.dot(ref, v))
                    sims.append(sim)
            else:
                missed += 1

            if draw_preview:
                img = bgr.copy()
                who = "NO FACE"
                color = (0, 0, 255)
                if d is not None:
                    x, y, w_, h_ = [int(v) for v in d["box"]]
                    ok = sim is not None and sim >= threshold
                    color = (0, 200, 0) if ok else (0, 90, 255)
                    cv2.rectangle(img, (x, y), (x + w_, y + h_), color, 2)
                    if sim is None:
                        who = "NO EMB"
                    else:
                        who = ("PASS %.2f" if sim >= threshold else "FAIL %.2f") % sim
                cv2.putText(img, "#%d %s" % (i + 1, who), (10, 28),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 3)
                cv2.putText(img, "#%d %s" % (i + 1, who), (10, 28),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 1)
                outs.append(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))

            per.append({"i": i, "sim": None if sim is None else round(sim, 4),
                        "box": None if d is None else [round(v, 1) for v in d["box"]]})

        if draw_preview and outs:
            arr = np.stack(outs).astype(np.float32) / 255.0
            preview = torch.from_numpy(arr)
        else:
            preview = images

        passed = sum(1 for s in sims if s >= threshold)
        avg = float(np.mean(sims)) if sims else 0.0
        lo = float(np.min(sims)) if sims else 0.0
        worst = sorted(per, key=lambda p: 9.9 if p["sim"] is None else p["sim"])[:5]
        report = {
            "ok": True,
            "threshold": threshold,
            "frames": limit,
            "detected": len(sims),
            "missing_face": missed,
            "avg_similarity": round(avg, 4),
            "min_similarity": round(lo, 4),
            "pass_rate": round(passed / max(1, len(sims)), 4),
            "verdict": "PASS" if (sims and avg >= threshold and passed / len(sims) >= 0.8) else "FAIL",
            "worst_frames": worst,
            "per_frame": per,
        }
        return (preview, json.dumps(report, ensure_ascii=False))


NODE_CLASS_MAPPINGS = {"MRFaceMatch": MRFaceMatch}
NODE_DISPLAY_NAME_MAPPINGS = {"MRFaceMatch": "盟航·真比脸质检"}
