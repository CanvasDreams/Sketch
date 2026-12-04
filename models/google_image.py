"""
Google Gemini image generation adapter for Sketch Studio v3.
Accepts provider_ratio and provider_resolution.
Labels merge-style images correctly.
"""

import base64
from urllib.parse import quote
import httpx
from models.common import GenerationError, check_response


def generate(settings, prompt, images, aspect_ratio, provider_size=None,
             provider_resolution="1K", transparent=False):
    if not settings.google_key:
        raise GenerationError("Set GOOGLE_API_KEY in .env and restart.")

    parts = [{"text": prompt}]
    is_merge = len(images) > 1

    for index, data in enumerate(images, 1):
        if index == 1:
            if is_merge:
                parts.append({"text": f"IMAGE {index}: photo {index} — subject to include."})
            else:
                parts.append({"text": "IMAGE 1: original photo, identity and composition."})
        else:
            parts.append({"text": f"IMAGE {index}: STYLE REFERENCE ONLY, not the subject."})
        parts.append({
            "inlineData": {
                "mimeType": "image/png",
                "data": base64.b64encode(data).decode(),
            }
        })

    ratio = aspect_ratio

    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "responseModalities": ["TEXT", "IMAGE"],
            "imageConfig": {
                "aspectRatio": ratio,
                "imageSize": provider_resolution,
            },
        },
    }

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{quote(settings.google_model, safe='')}:generateContent"
    )

    with httpx.Client(timeout=settings.timeout) as client:
        response = client.post(
            url,
            headers={"x-goog-api-key": settings.google_key},
            json=payload,
        )
    check_response(response)
    result = response.json()

    for candidate in result.get("candidates", []):
        for part in (candidate.get("content") or {}).get("parts", []):
            if part.get("thought"):
                continue
            inline = part.get("inlineData") or part.get("inline_data") or {}
            mime = inline.get("mimeType", inline.get("mime_type", ""))
            if inline.get("data") and mime.startswith("image/"):
                decoded = base64.b64decode(inline["data"], validate=True)
                return decoded, result.get("usageMetadata") or {}

    raise GenerationError(
        "Google returned no final image, possibly due to a safety block. "
        "No automatic retry was made."
    )