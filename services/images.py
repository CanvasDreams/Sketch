"""
Image processing for Sketch Studio.
Validates input images, normalizes them for provider consumption,
and normalizes provider output.
"""

from io import BytesIO
import warnings
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 25_000_000


def prepare_image(data):
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Each input must be non-empty and below 12 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as source:
                if source.width * source.height > MAX_PIXELS:
                    raise ValueError("Image exceeds 25 megapixels; resize before upload.")
                if source.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValueError("Only PNG, JPEG and WebP are supported.")
                image = ImageOps.exif_transpose(source).convert("RGBA")
                bg = Image.new("RGBA", image.size, "white")
                bg.alpha_composite(image)
                image = bg.convert("RGB")
                image.thumbnail((1536, 1536), Image.Resampling.LANCZOS)
                out = BytesIO()
                image.save(out, "PNG")
                return out.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("Invalid or oversized image. Upload a smaller PNG/JPEG/WebP.") from exc


def normalize_output(data, keep_alpha=False):
    """
    Normalize provider output to PNG bytes + (width, height).
    When keep_alpha=True, preserves RGBA mode (for background remove).
    """
    with Image.open(BytesIO(data)) as source:
        if source.width * source.height > MAX_PIXELS:
            raise ValueError("Provider returned an unexpectedly large image.")
        if keep_alpha and source.mode in ("RGBA", "LA", "PA"):
            image = source.convert("RGBA")
        else:
            image = source.convert("RGB")
        out = BytesIO()
        image.save(out, "PNG")
        return out.getvalue(), image.size


def has_alpha(image_bytes):
    """Return True if the PNG has a transparent alpha channel."""
    with Image.open(BytesIO(image_bytes)) as img:
        if img.mode == "RGBA":
            extrema = img.getextrema()
            if extrema and len(extrema) == 4:
                return extrema[3][0] < 255
        return False