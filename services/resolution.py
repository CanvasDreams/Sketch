"""
Output resolution handler for Sketch Studio v3.
Validates tiers, maps to provider parameters, and checks model support.
"""

RESOLUTION_TIERS = {"1K", "2K", "4K"}

# Google models that do NOT document 2K/4K (imageSize only 1K verified).
GOOGLE_LITE_MODELS = {"gemini-3.1-flash-lite-image"}

# OpenAI models documented to support arbitrary sizes.
OPENAI_ARBITRARY_SIZE_MODELS = {
    "gpt-image-2", "gpt-image-2-2026-04-21",
    "gpt-image-2.5-sunburst", "gpt-image-2.5-sunburst-2026-09-08",
    "gpt-image-2.5-flare", "gpt-image-2.5-flare-2026-09-08",
    "gpt-image-2.6-sunburst", "gpt-image-2.6-flare",
}


def validate_tier(tier: str) -> bool:
    """Return True if tier is one of 1K, 2K, 4K."""
    return tier in RESOLUTION_TIERS


def google_image_size(tier: str) -> str:
    """Return the Google imageSize parameter value."""
    if tier not in RESOLUTION_TIERS:
        return "1K"
    return tier


def is_openai_arbitrary_size_model(model: str) -> bool:
    """Return True if the OpenAI model supports arbitrary sizes."""
    return model in OPENAI_ARBITRARY_SIZE_MODELS


def is_tier_supported(provider: str, model: str, tier: str) -> tuple:
    """
    Return (supported: bool, reason: str | None).
    Google: 2K/4K blocked for lite models.
    OpenAI: 2K/4K blocked unless model supports arbitrary sizes.
    1K is always supported.
    """
    if tier == "1K":
        return True, None
    if provider == "Google" and model in GOOGLE_LITE_MODELS:
        return False, "2K and 4K are unverified for this model. Select 1K."
    if provider == "OpenAI" and not is_openai_arbitrary_size_model(model):
        return False, (
            "2K and 4K are undocumented for this model. "
            "Set OPENAI_ALLOW_UNVERIFIED_SIZES=true to test, or select 1K."
        )
    return True, None


def cost_preview_text(provider: str, model: str, tier: str, photo_count: int, pricing_data: dict) -> str:
    """Return a short cost preview string."""
    if tier not in RESOLUTION_TIERS:
        tier = "1K"
    try:
        rates = pricing_data.get(provider, {}).get(model, {})
    except (AttributeError, TypeError):
        rates = {}

    if provider == "Google":
        image_tokens_table = rates.get("image_tokens_by_size", {})
        image_tokens = image_tokens_table.get(tier)
        image_output_rate = rates.get("image_output")
        if image_tokens and image_output_rate:
            per_image = image_tokens * image_output_rate / 1_000_000
            total = per_image * photo_count
            if photo_count == 1:
                return f"About ${per_image:.4f} per image at {tier} (estimate)."
            else:
                return f"About ${per_image:.4f} per image at {tier}; {photo_count} images = about ${total:.4f} (estimate)."
        else:
            for_what = "this model" if not rates else f"{tier} on {model}"
            return f"Pricing info unavailable for {for_what}. Check after generation."
    elif provider == "OpenAI":
        if tier == "1K":
            return "1K cost depends on actual returned tokens; estimate shown after generation."
        else:
            return "Cost at 2K/4K depends on actual returned tokens. See after generation."

    return "Cost estimate shown after generation."