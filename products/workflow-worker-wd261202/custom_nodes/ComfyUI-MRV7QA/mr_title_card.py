import os
import torch
import numpy as np
from PIL import Image, ImageDraw, ImageFont

_HERE = os.path.dirname(os.path.abspath(__file__))
_CUSTOM = os.path.dirname(_HERE)
FONT_DIRS = [
    os.path.join(_CUSTOM, "ComfyUI_essentials", "fonts"),
    "/usr/share/fonts/truetype/wqy",
    "/usr/share/fonts/opentype/noto",
]


def _list_fonts():
    out = []
    for d in FONT_DIRS:
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.lower().endswith((".ttf", ".otf")):
                    out.append(f)
    return out or ["wqy-zenhei.ttf"]


def _font_path(name):
    for d in FONT_DIRS:
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return os.path.join(FONT_DIRS[0], _list_fonts()[0])


def _hex(c, default=(255, 255, 255)):
    s = str(c or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
        except Exception:
            pass
    return default


class MRTitleCard:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "width": ("INT", {"default": 1080, "min": 64, "max": 4096, "step": 2}),
            "height": ("INT", {"default": 1920, "min": 64, "max": 4096, "step": 2}),
            "frames": ("INT", {"default": 72, "min": 1, "max": 900}),
            "title": ("STRING", {"default": "盟航工坊", "multiline": True}),
            "subtitle": ("STRING", {"default": "", "multiline": True}),
            "footer": ("STRING", {"default": "", "multiline": True}),
            "bg": (["黑", "白"], {"default": "黑"}),
            "text_color": ("STRING", {"default": "#FFFFFF"}),
            "sub_color": ("STRING", {"default": "#B0B0B0"}),
            "font": (_list_fonts(),),
            "size_percent": ("INT", {"default": 9, "min": 1, "max": 40}),
            "fade_frames": ("INT", {"default": 12, "min": 0, "max": 300}),
            "layout": (["标题居中", "标题+副标题", "三段式", "底部一行"], {"default": "标题+副标题"}),
        }}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "make"
    CATEGORY = "mr/text"

    def make(self, width, height, frames, title, subtitle, footer, bg,
             text_color, sub_color, font, size_percent, fade_frames, layout):
        bgc = (0, 0, 0) if bg == "黑" else (255, 255, 255)
        img = Image.new("RGB", (int(width), int(height)), bgc)
        d = ImageDraw.Draw(img)
        fp = _font_path(font)
        base = max(8, int(height * size_percent / 100.0))
        ftitle = ImageFont.truetype(fp, base)
        fsub = ImageFont.truetype(fp, max(8, int(base * 0.52)))
        ffoot = ImageFont.truetype(fp, max(8, int(base * 0.40)))
        tc = _hex(text_color)
        sc = _hex(sub_color)

        def put(text, f, color, ratio_y):
            if not str(text or "").strip():
                return
            spacing = int(base * 0.22)
            bbox = d.multiline_textbbox((0, 0), str(text), font=f, spacing=spacing, align="center")
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
            x = (width - tw) / 2.0 - bbox[0]
            y = height * ratio_y - th / 2.0 - bbox[1]
            d.multiline_text((x, y), str(text), font=f, fill=color, spacing=spacing, align="center")

        if layout == "标题居中":
            put(title, ftitle, tc, 0.48)
        elif layout == "标题+副标题":
            put(title, ftitle, tc, 0.43)
            put(subtitle, fsub, sc, 0.55)
        elif layout == "三段式":
            put(title, ftitle, tc, 0.38)
            put(subtitle, fsub, sc, 0.50)
            put(footer, ffoot, sc, 0.86)
        else:
            put(title, fsub, tc, 0.86)
            put(subtitle, ffoot, sc, 0.92)

        arr = np.asarray(img, dtype=np.float32) / 255.0
        n = max(1, int(frames))
        out = np.repeat(arr[None, ...], n, axis=0)
        f = max(0, min(int(fade_frames), n // 2))
        if f > 0:
            bgv = np.asarray(bgc, dtype=np.float32) / 255.0
            for i in range(f):
                a = (i + 1) / float(f + 1)
                out[i] = bgv * (1 - a) + arr * a
                out[n - 1 - i] = bgv * (1 - a) + arr * a
        return (torch.from_numpy(out),)


NODE_CLASS_MAPPINGS = {"MRTitleCard": MRTitleCard}
NODE_DISPLAY_NAME_MAPPINGS = {"MRTitleCard": "盟航·片头片尾卡"}
