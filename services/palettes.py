"""
Palette (Silver/Gold) support for Sketch Studio v3.
AI-driven colour instructions embedded in the style prompt.
"""

from io import BytesIO
from PIL import Image

PALETTES = {
    "silver": {
        "label": "Silver",
        "instruction": "",
    },
    "gold": {
        "label": "Gold",
        "instruction": (
            "COLOUR OVERRIDE (Gold): replace every gray tone with gold tones. "
            "Hair, clothes and objects use solid gold #C9A227 and pure black #000000 only. "
            "Non-facial exposed skin uses a single uniform pale gold #F1E3A8 with sparse black contours. "
            "The background remains pure black #000000. Faces keep restrained soft shading in warm "
            "gold-toned grayscale. Keep flat, stencil-like rendering; no metallic reflections, no glow, "
            "no gradients outside the face."
        ),
    },
}

GOLD_FINISHES = {
    "flat": {"label": "Flat tone", "suffix": ""},
    "metallic": {
        "label": "Metallic foil",
        "suffix": (
            " Render the gold areas as polished metallic gold foil with subtle foil highlights."
        ),
    },
}


def build_palette_instruction(palette_name: str, finish: str = "flat") -> str:
    """
    Return the palette instruction string to insert into the prompt.
    Silver returns '' (empty) so the v2 prompt stays identical.
    Gold returns the instruction, optionally with a finish suffix.
    """
    p = PALETTES.get(palette_name)
    if p is None:
        return ""
    instruction = p["instruction"]
    if palette_name == "gold" and finish == "metallic":
        instruction += GOLD_FINISHES["metallic"]["suffix"]
    return instruction


def colour_check_warning(image_bytes: bytes, palette: str) -> str | None:
    """
    Local colour-check warning only — never alters the image.
    Returns a caption string, or None if the check passes.
    """
    if palette == "silver":
        return _check_silver(image_bytes)
    elif palette == "gold":
        return _check_gold(image_bytes)
    return None


def _check_silver(image_bytes: bytes) -> str | None:
    """Warn if more than 5% of non-black pixels are clearly coloured."""
    try:
        img = Image.open(BytesIO(image_bytes)).convert("HSV")
        coloured = 0
        non_black = 0
        for _, s, v in img.get_flattened_data():
            if v < 10:
                continue
            non_black += 1
            if s > 30:
                coloured += 1
        if non_black > 0 and (coloured / non_black) > 0.05:
            return (
                "Colour check: this Silver result has noticeable colour. "
                "Try regenerating for a truer grayscale."
            )
    except Exception:
        pass
    return None


def _check_gold(image_bytes: bytes) -> str | None:
    """Warn if fewer than 50% of non-black pixels have a warm hue (35-55 degrees in HSV)."""
    try:
        img = Image.open(BytesIO(image_bytes)).convert("HSV")
        warm = 0
        non_black = 0
        for h, _, v in img.get_flattened_data():
            if v < 10:
                continue
            non_black += 1
            if 35 <= h <= 55:
                warm += 1
        if non_black > 0 and (warm / non_black) < 0.50:
            return (
                "Colour check: this Gold result may not follow the gold palette. "
                "Try regenerating."
            )
    except Exception:
        pass
    return None