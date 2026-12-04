"""
Prompt builder for Sketch Studio v3.
Reads the style-specific prompt file and fills all placeholders.
Tolerates missing placeholders — leaves no literal {...} behind.
"""

from pathlib import Path

PROMPT_DIR = Path(__file__).resolve().parents[1] / "prompts"
PROMPT_FILE = Path(__file__).resolve().parents[1] / "prompts" / "portrait.txt"


def build_prompt(style_key: str = "portrait", **kwargs):
    """
    Read the prompt file for the given style and fill all placeholders.
    kwargs can include: aspect_ratio, canvas_note_text, palette_instruction,
    subject_notes, background_instruction, painting_style, caricature_level,
    collage_layout, collage_gap, collage_background, combine_layout, n, index.
    """
    prompt_file = PROMPT_DIR / f"{style_key}.txt"
    if not prompt_file.exists():
        return _legacy_prompt(kwargs)

    text = prompt_file.read_text(encoding="utf-8")

    replacements = {
        "{aspect_ratio}": kwargs.get("aspect_ratio", "3:4"),
        "{canvas_note}": kwargs.get("canvas_note_text", ""),
        "{palette_instruction}": kwargs.get("palette_instruction", ""),
        "{subject_notes}": kwargs.get("subject_notes",
                                       "None. Preserve the original subjects faithfully."),
        "{background_instruction}": kwargs.get("background_instruction", ""),
        "{painting_style}": kwargs.get("painting_style",
                                       "painterly digital painting with rich colour and visible brush strokes"),
        "{caricature_level}": kwargs.get("caricature_level", "medium"),
        "{collage_layout}": kwargs.get("collage_layout", "Auto"),
        "{collage_gap}": kwargs.get("collage_gap", "Small"),
        "{collage_background}": kwargs.get("collage_background", "White"),
        "{combine_layout}": kwargs.get("combine_layout",
                                       "Group portrait, natural arrangement"),
        "{n}": str(kwargs.get("n", 1)),
        "{index}": str(kwargs.get("index", 1)),
    }

    for placeholder, value in replacements.items():
        text = text.replace(placeholder, value)

    # Remove lines that still contain unprocessed placeholders (literal braces)
    cleaned = []
    for line in text.split("\n"):
        stripped = line.strip()
        if "{" in stripped and "}" in stripped:
            # Check if it's a leftover placeholder (not legitimate content with braces)
            if stripped.startswith("{") and stripped.endswith("}"):
                continue  # skip leftover placeholder line
        cleaned.append(line)

    result = "\n".join(cleaned)

    # Collapse multiple blank lines
    while "\n\n\n" in result:
        result = result.replace("\n\n\n", "\n\n")

    return result.strip()


def _legacy_prompt(kwargs) -> str:
    """Backward compat: read the v2 poritait.txt for old-style calls."""
    try:
        return PROMPT_FILE.read_text(encoding="utf-8").replace(
            "{aspect_ratio}", kwargs.get("aspect_ratio", "3:4")
        ).replace(
            "{subject_notes}",
            kwargs.get("subject_notes",
                       "None. Preserve the original subjects faithfully.")
        ).replace("{palette_instruction}", kwargs.get("palette_instruction", ""))
    except FileNotFoundError:
        return "Prcess the photo and produce the requested output."