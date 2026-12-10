"""
Generation orchestrator for Sketch Studio v3.
Dispatches to the correct provider adapter with a GenerationRequest dict.
"""

import hashlib
import time
from datetime import datetime, timezone
import httpx
from models import openai_image, google_image
from models.common import GenerationError
from services.images import normalize_output, prepare_image
from services.pricing import estimate_cost


def generate_single(settings, provider, req):
    """
    Generate ONE image from the given request dict.

    req fields:
      - prompt: str
      - images: list[bytes]  (photos first, then refs, then optional background)
      - provider_ratio: str   (Google aspect ratio, e.g. "3:4")
      - provider_size: str | None (OpenAI size, e.g. "1024x1536")
      - provider_resolution: str ("1K", "2K", "4K")
      - transparent: bool     (OpenAI background=transparent)
    """
    start = time.monotonic()
    backend = openai_image if provider == "OpenAI" else google_image
    model = settings.openai_model if provider == "OpenAI" else settings.google_model

    try:
        raw, usage = backend.generate(
            settings, req["prompt"], req["images"],
            req.get("provider_ratio", "3:4"),
            provider_size=req.get("provider_size"),
            provider_resolution=req.get("provider_resolution", "1K"),
            transparent=req.get("transparent", False),
        )
        keep_alpha = req.get("transparent", False)
        png, size = normalize_output(raw, keep_alpha=keep_alpha)
    except httpx.TimeoutException as exc:
        raise GenerationError(
            "Request timed out. The provider may still have processed and billed it. "
            "No automatic retry was made."
        ) from exc
    except httpx.TransportError as exc:
        raise GenerationError(
            "Network connection failed. Verify provider usage before manually retrying."
        ) from exc

    try:
        cost = estimate_cost(provider, model, usage,
                             resolution_tier=req.get("provider_resolution", "1K"))
    except (KeyError, ValueError, TypeError):
        cost = {
            "estimated_usd": None, "known_subtotal_usd": None, "status": "unavailable",
            "notes": ["Provider usage or pricing format could not be priced safely."],
        }

    return {
        "image": png,
        "metadata": {
            "schema_version": 3,
            "provider": provider,
            "model": model,
            "dimensions": list(size),
            "aspect_ratio_requested": req.get("provider_ratio", "3:4"),
            "resolution_tier": req.get("provider_resolution", "1K"),
            "quality": settings.quality if provider == "OpenAI" else "provider default",
            "seconds": round(time.monotonic() - start, 2),
            "usage": usage,
            "cost": cost,
            "prompt": req["prompt"],
            "prompt_sha256": hashlib.sha256(req["prompt"].encode()).hexdigest(),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "reference_count": len(req["images"]) - 1,
        },
    }


def generate_edit(settings, provider, existing_image_bytes, edit_instruction,
                   original_prompt="", provider_ratio="3:4", provider_size=None,
                   resolution="1K"):
    """
    Edit an already-generated image by sending it back to the AI
    with a text edit instruction.

    Parameters
    ----------
    existing_image_bytes : PNG bytes of the generated image.
    edit_instruction : str — what to change (e.g. "make the face brighter").
    original_prompt : str — the original prompt for context.
    provider_ratio, provider_size, resolution : generation params.

    Returns
    -------
    Same dict as generate_single() — {image, metadata}.
    """
    # Build edit prompt combining original context + edit instruction
    edit_prompt = f"EDIT the provided image as instructed.\n\nOriginal context: {original_prompt}\n\nEdit instruction: {edit_instruction}\n\nMake ONLY the requested changes. Preserve everything else exactly as in the provided image."

    inputs = [prepare_image(existing_image_bytes)]

    gen_request = {
        "prompt": edit_prompt,
        "images": inputs,
        "provider_ratio": provider_ratio,
        "provider_size": provider_size,
        "provider_resolution": resolution,
        "transparent": False,
    }

    return generate_single(settings, provider, gen_request)