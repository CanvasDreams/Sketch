"""
Canvas size mapping for Sketch Studio v3.
Converts centimetre dimensions to nearest provider aspect ratio,
then fits the generated image to the exact target ratio via pad or crop.
"""

import math
from io import BytesIO
from PIL import Image

# Google Gemini aspect ratios documented for Nano Banana models.
GOOGLE_ASPECT_RATIOS = [
    "1:1", "1:4", "1:8", "2:3", "3:2", "3:4",
    "4:1", "4:3", "4:5", "5:4", "8:1", "9:16",
    "16:9", "21:9",
]

# Standard OpenAI sizes for 1K tier.
OPENAI_1K_SIZES = {
    "1:1": "1024x1024",
    "3:4": "1024x1536",
    "4:3": "1536x1024",
}


def cm_to_ratio(width_cm: float, height_cm: float) -> float:
    """Return width/height ratio from centimetre dimensions."""
    if height_cm <= 0 or width_cm <= 0:
        raise ValueError("Canvas dimensions must be positive.")
    return width_cm / height_cm


def nearest_google_aspect_ratio(target: float) -> str:
    """Return the closest Google aspectRatio string by minimising |log(target/candidate)|."""
    best = None
    best_log = float("inf")
    for ratio_str in GOOGLE_ASPECT_RATIOS:
        w_str, h_str = ratio_str.split(":")
        candidate = float(w_str) / float(h_str)
        diff = abs(math.log(target / candidate))
        if diff < best_log:
            best_log = diff
            best = ratio_str
    return best


def nearest_openai_size_1k(target: float) -> str:
    """Return the closest OpenAI 1K size string by minimising |log(target/candidate)|."""
    best = None
    best_log = float("inf")
    for candidate in OPENAI_1K_SIZES.values():
        w_str, h_str = candidate.split("x")
        ratio = float(w_str) / float(h_str)
        diff = abs(math.log(target / ratio))
        if diff < best_log:
            best_log = diff
            best = candidate
    return best


def openai_size_for_tier(target_ratio: float, tier: str, allow_unverified: bool = False):
    """
    Return (size_str, long_edge) for a non-1K tier, or None if unsupported.
    Size must satisfy: both edges divisible by 16, ratio within 1:3 to 3:1,
    max edge 3840.  2K ≈ 2048 long, 4K ≈ up to 3840 long.
    """
    if tier == "1K":
        return nearest_openai_size_1k(target_ratio), None

    if tier == "2K":
        long_edge = 2048
    elif tier == "4K":
        long_edge = 3840
    else:
        return None, None

    if not allow_unverified:
        return None, long_edge

    if target_ratio < 1 / 3 or target_ratio > 3:
        return None, long_edge

    if target_ratio >= 1:
        width = long_edge
        height = round(long_edge / target_ratio / 16) * 16
    else:
        height = long_edge
        width = round(long_edge * target_ratio / 16) * 16

    width = max(16, min(width, 3840))
    height = max(16, min(height, 3840))

    actual_ratio = width / height
    if actual_ratio < 1 / 3 or actual_ratio > 3:
        return None, long_edge

    return f"{width}x{height}", long_edge


def fit_to_ratio(image_bytes: bytes, target_ratio: float, mode: str = "pad",
                 bg_color: tuple = (0, 0, 0)):
    """
    Pad or crop the image to exactly match target_ratio.
    mode: 'pad' — extend with bg_color; 'crop' — centre-crop.
    Returns (png_bytes, (width, height)).
    Never stretches or upscales.
    """
    img = Image.open(BytesIO(image_bytes))
    if img.mode != "RGB":
        img = img.convert("RGB")
    w, h = img.size
    current_ratio = w / h

    eps = 1e-9
    if abs(current_ratio - target_ratio) < eps:
        out = BytesIO()
        img.save(out, "PNG")
        return out.getvalue(), img.size

    if mode == "pad":
        if current_ratio < target_ratio:
            new_w = round(h * target_ratio)
            new_h = h
        else:
            new_w = w
            new_h = round(w / target_ratio)
        new_w = max(1, new_w)
        new_h = max(1, new_h)
        canvas = Image.new("RGB", (new_w, new_h), bg_color)
        left = (new_w - w) // 2
        top = (new_h - h) // 2
        canvas.paste(img, (left, top))
        result = canvas
    elif mode == "crop":
        if current_ratio > target_ratio:
            new_w = round(h * target_ratio)
            new_w = min(new_w, w)
            left = (w - new_w) // 2
            result = img.crop((left, 0, left + new_w, h))
        else:
            new_h = round(w / target_ratio)
            new_h = min(new_h, h)
            top = (h - new_h) // 2
            result = img.crop((0, top, w, top + new_h))
    else:
        raise ValueError(f"Unknown fit mode: {mode}")

    out = BytesIO()
    result.save(out, "PNG")
    return out.getvalue(), result.size


def ppi_note(pixels_long_edge: int, cm_long_edge: float) -> str:
    """Return a short string like 'Long edge 1200 px over 70 cm is about 44 PPI'."""
    inches = cm_long_edge / 2.54
    if inches <= 0:
        return ""
    ppi = round(pixels_long_edge / inches)
    return f"Long edge {pixels_long_edge} px over {cm_long_edge:.0f} cm is about {ppi} PPI."


def default_canvas():
    """Return the default canvas as (width_cm, height_cm, orientation)."""
    return 60.0, 80.0, "portrait"


def canvas_note(width_cm: float, height_cm: float, orientation: str) -> str:
    """Return a human-readable canvas note for embedding in prompts."""
    return f"Target canvas {width_cm:.0f} x {height_cm:.0f} cm, {orientation}."