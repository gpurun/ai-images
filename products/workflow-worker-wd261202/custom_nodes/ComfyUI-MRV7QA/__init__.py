from .mr_text_overlay import NODE_CLASS_MAPPINGS as _A, NODE_DISPLAY_NAME_MAPPINGS as _B
from .mr_title_card import NODE_CLASS_MAPPINGS as _C, NODE_DISPLAY_NAME_MAPPINGS as _D
from .mr_face_match import NODE_CLASS_MAPPINGS as _E, NODE_DISPLAY_NAME_MAPPINGS as _F
from .mr_face_multi import NODE_CLASS_MAPPINGS as _G, NODE_DISPLAY_NAME_MAPPINGS as _H
from .mr_shot_check import NODE_CLASS_MAPPINGS as _I, NODE_DISPLAY_NAME_MAPPINGS as _J
from .mr_sharp_check import NODE_CLASS_MAPPINGS as _K, NODE_DISPLAY_NAME_MAPPINGS as _L

NODE_CLASS_MAPPINGS = {**_A, **_C, **_E, **_G, **_I, **_K}
NODE_DISPLAY_NAME_MAPPINGS = {**_B, **_D, **_F, **_H, **_J, **_L}
