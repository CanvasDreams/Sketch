"""
Style registry for Sketch Studio v3.
Maps each art style to its prompt file, processing mode, photo limits and options.
"""

STYLES = {
    "portrait": {
        "label": "1 · Portrait (current)",
        "prompt_file": "prompts/portrait.txt",
        "mode": "per_photo", "min_photos": 1, "max_photos": 1,
        "palette": True,
    },
    "mono_flat": {
        "label": "2 · Mono Flat Portrait",
        "prompt_file": "prompts/mono_flat.txt",
        "mode": "per_photo", "min_photos": 1, "max_photos": 1,
        "palette": True,
    },
    "retouch": {
        "label": "3 · Photo Retouch",
        "prompt_file": "prompts/retouch.txt",
        "mode": "per_photo", "min_photos": 1, "max_photos": 1,
        "palette": False,
    },
    "background": {
        "label": "4 · Background Remove / Change",
        "prompt_file": "prompts/background.txt",
        "mode": "per_photo", "min_photos": 1, "max_photos": 1,
        "palette": False,
    },
    "pencil": {
        "label": "5 · Digital Pencil Drawing",
        "prompt_file": "prompts/pencil.txt",
        "mode": "per_photo", "min_photos": 1, "max_photos": 1,
        "palette": False,
    },
    "painting": {
        "label": "6 · Digital Painting",
        "prompt_file": "prompts/painting.txt",
        "mode": "per_photo", "min_photos": 1, "max_photos": 1,
        "palette": False,
    },
    "caricature": {
        "label": "7 · Caricature",
        "prompt_file": "prompts/caricature.txt",
        "mode": "per_photo", "min_photos": 1, "max_photos": 1,
        "palette": False,
    },
    "combine": {
        "label": "8 · Combine pictures into one",
        "prompt_file": "prompts/combine.txt",
        "mode": "merge", "min_photos": 2, "max_photos": 10,
        "palette": False,
    },
    "collage": {
        "label": "9 · Photo Collage",
        "prompt_file": "prompts/collage.txt",
        "mode": "merge", "min_photos": 2, "max_photos": 9,
        "palette": False,
    },
}


def get_style(style_key):
    """Return the style dict or None."""
    return STYLES.get(style_key)


def list_style_keys():
    """Return style keys in display order."""
    return list(STYLES.keys())


def style_supports_palette(style_key):
    """True if the style shows Silver/Gold controls."""
    s = STYLES.get(style_key)
    return s is not None and s["palette"]


def is_merge_mode(style_key):
    """True if the style sends all photos in one request."""
    s = STYLES.get(style_key)
    return s is not None and s["mode"] == "merge"


def is_per_photo_mode(style_key):
    """True if the style processes each photo separately."""
    s = STYLES.get(style_key)
    return s is not None and s["mode"] == "per_photo"


def validate_photo_count(style_key, count):
    """Return (ok: bool, message: str | None)."""
    s = STYLES.get(style_key)
    if s is None:
        return False, "Unknown style."
    if count < s["min_photos"]:
        return False, f"At least {s['min_photos']} photo(s) required for this style."
    if count > s["max_photos"]:
        return False, f"At most {s['max_photos']} photo(s) allowed for this style."
    return True, None