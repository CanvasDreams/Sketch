"""
Frame extension service for Sketch Studio v3.
Adds canvas-wrapping border on each side.
Client can adjust width, color, and fill mode from the UI.
Default color: gray (for canvas wrap look).
"""

from io import BytesIO
from PIL import Image


def apply_frame_extension(
    image_bytes: bytes,
    canvas_width_cm: float,
    canvas_height_cm: float,
    frame_width_cm: float = 5.0,
    fill_mode: str = "color",
    fill_color: tuple = (192, 192, 192),
) -> tuple[bytes, tuple[int, int]]:
    """
    Extend the generated image by *frame_width_cm* on each side.

    Parameters
    ----------
    image_bytes : PNG bytes of the generated sketch.
    canvas_width_cm, canvas_height_cm : physical canvas dimensions in cm.
    frame_width_cm : how many cm to add on each side (default 5).
    fill_mode : "color" for solid colour, "mirror" to mirror edge pixels.
    fill_color : RGB tuple for the border fill when fill_mode="color".

    Returns
    -------
    (png_bytes, (new_width, new_height))
    """
    img = Image.open(BytesIO(image_bytes))
    if img.mode != "RGB":
        img = img.convert("RGB")
    w, h = img.size

    if canvas_width_cm <= 0 or canvas_height_cm <= 0:
        raise ValueError("Canvas dimensions must be positive.")

    ppc_x = w / canvas_width_cm
    ppc_y = h / canvas_height_cm

    frame_px_x = round(frame_width_cm * ppc_x)
    frame_px_y = round(frame_width_cm * ppc_y)

    new_w = w + 2 * frame_px_x
    new_h = h + 2 * frame_px_y

    if fill_mode == "mirror":
        canvas = Image.new("RGB", (new_w, new_h))
        canvas.paste(img, (frame_px_x, frame_px_y))
        top_strip = img.crop((0, 0, w, frame_px_y)).transpose(Image.FLIP_TOP_BOTTOM)
        canvas.paste(top_strip, (frame_px_x, 0))
        bot_strip = img.crop((0, h - frame_px_y, w, h)).transpose(Image.FLIP_TOP_BOTTOM)
        canvas.paste(bot_strip, (frame_px_x, new_h - frame_px_y))
        left_strip = img.crop((0, 0, frame_px_x, h)).transpose(Image.FLIP_LEFT_RIGHT)
        canvas.paste(left_strip, (0, frame_px_y))
        right_strip = img.crop((w - frame_px_x, 0, w, h)).transpose(Image.FLIP_LEFT_RIGHT)
        canvas.paste(right_strip, (new_w - frame_px_x, frame_px_y))
        corner_tl = img.crop((0, 0, frame_px_x, frame_px_y)).transpose(Image.FLIP_TOP_BOTTOM).transpose(Image.FLIP_LEFT_RIGHT)
        canvas.paste(corner_tl, (0, 0))
        corner_tr = img.crop((w - frame_px_x, 0, w, frame_px_y)).transpose(Image.FLIP_TOP_BOTTOM).transpose(Image.FLIP_LEFT_RIGHT)
        canvas.paste(corner_tr, (new_w - frame_px_x, 0))
        corner_bl = img.crop((0, h - frame_px_y, frame_px_x, h)).transpose(Image.FLIP_TOP_BOTTOM).transpose(Image.FLIP_LEFT_RIGHT)
        canvas.paste(corner_bl, (0, new_h - frame_px_y))
        corner_br = img.crop((w - frame_px_x, h - frame_px_y, w, h)).transpose(Image.FLIP_TOP_BOTTOM).transpose(Image.FLIP_LEFT_RIGHT)
        canvas.paste(corner_br, (new_w - frame_px_x, new_h - frame_px_y))
    else:
        canvas = Image.new("RGB", (new_w, new_h), fill_color)
        canvas.paste(img, (frame_px_x, frame_px_y))

    out = BytesIO()
    canvas.save(out, "PNG")
    return out.getvalue(), (new_w, new_h)


def estimate_frame_pixels(
    canvas_width_cm: float,
    canvas_height_cm: float,
    image_width_px: int,
    image_height_px: int,
    frame_width_cm: float = 5.0,
) -> tuple[int, int, int, int]:
    """Return (frame_px_x, frame_px_y, new_w, new_h) for informational display."""
    ppc_x = image_width_px / canvas_width_cm
    ppc_y = image_height_px / canvas_height_cm
    fx = round(frame_width_cm * ppc_x)
    fy = round(frame_width_cm * ppc_y)
    return fx, fy, image_width_px + 2 * fx, image_height_px + 2 * fy