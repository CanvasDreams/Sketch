"""
Frame extension service for Sketch Studio v3.
Two-layer border: outer gray (2cm) + inner black (3cm) = 5cm total each side.
Optional logo at top-centre of the outer gray border.
"""

from io import BytesIO
from pathlib import Path
from PIL import Image

# ── Logo ─────────────────────────────────────────────────────────────
ASSETS_DIR = Path(__file__).resolve().parents[1] / "assets"
LOGO_PATH = ASSETS_DIR / "logo.png"


def _load_logo(max_size_px: int = 300) -> Image.Image | None:
    """Load logo from assets/logo.png, return RGBA Image or None."""
    if not LOGO_PATH.exists():
        return None
    try:
        logo = Image.open(LOGO_PATH).convert("RGBA")
        logo.thumbnail((max_size_px, max_size_px), Image.Resampling.LANCZOS)
        return logo
    except (OSError, ValueError):
        return None


# ── Frame extension ──────────────────────────────────────────────────

def apply_frame_extension(
    image_bytes: bytes,
    canvas_width_cm: float,
    canvas_height_cm: float,
    outer_width_cm: float = 2.0,
    inner_width_cm: float = 3.0,
    outer_color: tuple = (192, 192, 192),
    inner_color: tuple = (0, 0, 0),
    logo_bytes: bytes | None = None,
    logo_at_top: bool = True,
) -> tuple[bytes, tuple[int, int]]:
    """
    Extend image with a two-layer border:
      outer (gray, 2cm) + inner (black, 3cm) = 5cm total each side.
    Logo (if provided) is placed at top-centre of the outer band.
    Falls back to assets/logo.png if no logo_bytes given.

    Returns (png_bytes, (new_width, new_height)).
    """
    img = Image.open(BytesIO(image_bytes))
    if img.mode != "RGB":
        img = img.convert("RGB")
    w, h = img.size

    if canvas_width_cm <= 0 or canvas_height_cm <= 0:
        raise ValueError("Canvas dimensions must be positive.")

    total_cm = outer_width_cm + inner_width_cm
    ppc_x = w / canvas_width_cm
    ppc_y = h / canvas_height_cm

    outer_px_x = round(outer_width_cm * ppc_x)
    outer_px_y = round(outer_width_cm * ppc_y)
    inner_px_x = round(inner_width_cm * ppc_x)
    inner_px_y = round(inner_width_cm * ppc_y)

    new_w = w + 2 * (outer_px_x + inner_px_x)
    new_h = h + 2 * (outer_px_y + inner_px_y)

    # 1. Outer layer (gray)
    canvas = Image.new("RGB", (new_w, new_h), outer_color)

    # 2. Inner layer (black) — paste on top of outer
    inner_left = outer_px_x
    inner_top = outer_px_y
    inner_w = new_w - 2 * outer_px_x
    inner_h = new_h - 2 * outer_px_y
    inner_layer = Image.new("RGB", (inner_w, inner_h), inner_color)
    canvas.paste(inner_layer, (inner_left, inner_top))

    # 3. Original image in centre
    img_left = outer_px_x + inner_px_x
    img_top = outer_px_y + inner_px_y
    canvas.paste(img, (img_left, img_top))

    # 4. Logo — top-centre of the outer (gray) band
    logo = None
    if logo_bytes is not None:
        try:
            logo = Image.open(BytesIO(logo_bytes)).convert("RGBA")
        except (OSError, ValueError):
            logo = None
    if logo is None:
        logo = _load_logo(max_size_px=int(new_w * 0.4))

    if logo is not None:
        # Logo size: 40% of total image width, max height = outer band * 3
        max_logo_w = int(new_w * 0.4)
        max_logo_h = max(int(outer_px_y * 2.5), 80)
        logo.thumbnail((max_logo_w, max_logo_h), Image.Resampling.LANCZOS)
        lx = (new_w - logo.width) // 2
        ly = max(2, (outer_px_y - logo.height) // 2)
        canvas_rgba = canvas.convert("RGBA")
        canvas_rgba.paste(logo, (lx, ly), logo)
        canvas = canvas_rgba.convert("RGB")

    out = BytesIO()
    canvas.save(out, "PNG")
    return out.getvalue(), (new_w, new_h)


def estimate_frame_pixels(
    canvas_width_cm: float,
    canvas_height_cm: float,
    image_width_px: int,
    image_height_px: int,
    outer_width_cm: float = 2.0,
    inner_width_cm: float = 3.0,
) -> tuple[int, int, int, int, int, int]:
    """Return (outer_px, inner_px, new_w, new_h) for display."""
    ppc_x = image_width_px / canvas_width_cm
    ppc_y = image_height_px / canvas_height_cm
    ox = round(outer_width_cm * ppc_x)
    oy = round(outer_width_cm * ppc_y)
    ix = round(inner_width_cm * ppc_x)
    iy = round(inner_width_cm * ppc_y)
    return ox, oy, ix, iy, image_width_px + 2 * (ox + ix), image_height_px + 2 * (oy + iy)