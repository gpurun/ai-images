
import os
import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont, ImageColor

# 复用 essentials 的字体目录，中文字体 wqy-zenhei.ttf 已放于此
FONTS_DIR = next((d for d in ["/usr/share/fonts/truetype/wqy", "/usr/share/fonts/opentype/noto", "/root/ComfyUI2/custom_nodes/ComfyUI_essentials/fonts"] if os.path.isdir(d)), "/usr/share/fonts")


class MRTextOverlay:
    """盟航·批量烧字幕：支持中文、支持视频帧批次、不受 PIL 默认字体限制"""

    @classmethod
    def INPUT_TYPES(cls):
        try:
            fonts = sorted(f for f in os.listdir(FONTS_DIR)
                           if f.lower().endswith((".ttf", ".otf", ".ttc")))
        except Exception:
            fonts = []
        if not fonts:
            fonts = ["<FONTS_DIR 无字体>"]
        return {
            "required": {
                "images": ("IMAGE",),
                "text": ("STRING", {"multiline": True, "default": ""}),
                "font": (fonts,),
                "size_percent": ("FLOAT", {"default": 4.5, "min": 0.5, "max": 50.0, "step": 0.5}),
                "color": ("STRING", {"default": "#FFFFFF"}),
                "position": (["bottom", "top", "center"],),
                "margin_percent": ("FLOAT", {"default": 6.0, "min": 0.0, "max": 40.0, "step": 0.5}),
                "outline": ("BOOLEAN", {"default": True}),
                "line_spacing": ("INT", {"default": 8, "min": 0, "max": 200, "step": 1}),
            },
        }

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "run"
    CATEGORY = "mr/text"

    def run(self, images, text, font, size_percent, color, position, margin_percent, outline, line_spacing):
        if not text or not text.strip():
            return (images,)

        text = text.replace("\\n", "\n")
        h, w = int(images.shape[1]), int(images.shape[2])
        size = max(8, int(round(size_percent / 100.0 * h)))
        fnt = ImageFont.truetype(os.path.join(FONTS_DIR, font), size)

        rgb = ImageColor.getrgb(color)
        stroke = max(1, size // 18) if outline else 0

        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        bbox = d.multiline_textbbox((0, 0), text, font=fnt, spacing=line_spacing,
                                    align="center", stroke_width=stroke)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        margin = int(margin_percent / 100.0 * h)

        x = (w - tw) // 2 - bbox[0]
        if position == "bottom":
            y = h - th - margin - bbox[1]
        elif position == "top":
            y = margin - bbox[1]
        else:
            y = (h - th) // 2 - bbox[1]

        d.multiline_text((x, y), text, font=fnt, fill=rgb + (255,),
                         spacing=line_spacing, align="center",
                         stroke_width=stroke, stroke_fill=(0, 0, 0, 255))

        arr = torch.from_numpy(np.array(layer)).to(images.dtype) / 255.0
        alpha = arr[..., 3:4]
        over = arr[..., :3]
        return (images * (1 - alpha) + over * alpha,)


NODE_CLASS_MAPPINGS = {"MRTextOverlay": MRTextOverlay}
NODE_DISPLAY_NAME_MAPPINGS = {"MRTextOverlay": "盟航·批量烧字幕"}
