"""
OpenAI GPT Image adapter for Sketch Studio v3.
Accepts provider_size and transparent flag.
"""

import base64
import httpx
from models.common import GenerationError, check_response


def generate(settings, prompt, images, aspect_ratio, provider_size=None,
             provider_resolution="1K", transparent=False):
    if not settings.openai_key:
        raise GenerationError("Set OPENAI_API_KEY in .env and restart.")
    if settings.openai_model in {"gpt-4o-image", "gpt-4o"}:
        raise GenerationError(
            "The historical tool label is not an Images API model ID. "
            "Configure an available GPT Image API model."
        )

    # Determine size
    size = provider_size
    if not size:
        from services.canvas import nearest_openai_size_1k
        target_ratio = _ratio_from_string(aspect_ratio)
        size = nearest_openai_size_1k(target_ratio)

    payload = {
        "model": settings.openai_model,
        "prompt": prompt,
        "n": "1",
        "size": size,
        "quality": settings.quality,
        "output_format": "png",
    }
    if transparent:
        payload["background"] = "transparent"

    uploads = [
        ("image[]", (f"input_{index}.png", data, "image/png"))
        for index, data in enumerate(images, 1)
    ]

    with httpx.Client(timeout=settings.timeout) as client:
        response = client.post(
            "https://api.openai.com/v1/images/edits",
            headers={"Authorization": f"Bearer {settings.openai_key}"},
            data=payload,
            files=uploads,
        )
    check_response(response)
    result = response.json()
    entries = result.get("data") or []
    if not entries or not entries[0].get("b64_json"):
        raise GenerationError(
            "OpenAI returned no image. Review inputs and provider restrictions."
        )
    return base64.b64decode(entries[0]["b64_json"], validate=True), result.get("usage") or {}


def _ratio_from_string(ratio_str: str) -> float:
    """Convert '3:4' or '1024x1536' to a float ratio."""
    if "x" in ratio_str:
        parts = ratio_str.split("x")
        return float(parts[0]) / float(parts[1])
    elif ":" in ratio_str:
        parts = ratio_str.split(":")
        return float(parts[0]) / float(parts[1])
    return 0.75