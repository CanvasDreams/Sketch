"""
Pricing estimation for Sketch Studio v3.
Uses pricing.json rates to estimate per-request cost.
Now size-aware for Google (image_tokens_by_size).
"""

import json
from pathlib import Path

PRICING_PATH = Path(__file__).resolve().parents[1] / "pricing.json"


def estimate_cost(provider, model, usage, rates_path=None, resolution_tier="1K"):
    base = {
        "currency": "USD", "estimated_usd": None, "known_subtotal_usd": None,
        "status": "unavailable", "notes": [], "breakdown_usd": {},
        "notice": "Estimate only; provider billing dashboard is authoritative. "
                  "Excludes taxes, hosting and failed requests.",
    }
    try:
        rates = json.loads(Path(rates_path or PRICING_PATH).read_text(encoding="utf-8"))
        rates = rates[provider][model]
    except (OSError, ValueError, KeyError):
        base["notes"] = ["No matching rates configured for this exact model ID in pricing.json."]
        return base

    base["rates_snapshot"] = rates
    pieces = {}
    notes = []
    complete = True

    def add(label, tokens, rate):
        pieces[label] = max(0, tokens) * rate / 1_000_000

    if provider == "OpenAI":
        detail = usage.get("input_tokens_details") or {}
        cached = detail.get("cached_tokens", 0)
        cached_split = detail.get("cached_tokens_details") or {}
        if "text_tokens" in detail and "image_tokens" in detail:
            text, image = detail["text_tokens"], detail["image_tokens"]
            if cached and not ("text_tokens" in cached_split and "image_tokens" in cached_split):
                complete = False
                notes.append("Cached input lacks a text/image breakdown; input cost is not guessed.")
            else:
                ct, ci = cached_split.get("text_tokens", 0), cached_split.get("image_tokens", 0)
                if ct > text or ci > image:
                    complete = False
                    notes.append("Inconsistent cached input counts; input cost unavailable.")
                else:
                    add("text_input", text - ct, rates["text_input"])
                    add("image_input", image - ci, rates["image_input"])
                    add("cached_text_input", ct, rates["cached_text_input"])
                    add("cached_image_input", ci, rates["cached_image_input"])
        else:
            complete = False
            notes.append("Missing input text/image token breakdown.")
        if "output_tokens" in usage:
            add("image_output", usage["output_tokens"], rates["image_output"])
        else:
            complete = False
            notes.append("Output token count not returned.")

    elif provider == "Google":
        if "promptTokenCount" in usage and not usage.get("cachedContentTokenCount", 0):
            add("input", usage["promptTokenCount"], rates["input"])
        else:
            complete = False
            notes.append("Input usage missing or cached input pricing not configured.")

        output_details = usage.get("candidatesTokensDetails") or []
        image_tokens = sum(
            item.get("tokenCount", 0) for item in output_details if item.get("modality") == "IMAGE"
        )
        text_tokens = sum(
            item.get("tokenCount", 0) for item in output_details if item.get("modality") == "TEXT"
        )

        if image_tokens:
            add("image_output", image_tokens, rates["image_output"])
            if "candidatesTokenCount" in usage:
                text_tokens = max(text_tokens, usage["candidatesTokenCount"] - image_tokens)
            add("text_output", text_tokens, rates["text_output"])
        else:
            # Size-aware fallback
            size_table = rates.get("image_tokens_by_size", {})
            if not size_table:
                size_table = {"1K": 1120}
            image_tokens = size_table.get(resolution_tier, size_table.get("1K", 1120))
            add("image_output", image_tokens, rates["image_output"])
            notes.append(
                f"Image modality count unavailable: assumed {image_tokens} image tokens "
                f"for {resolution_tier} output."
            )
            if "candidatesTokenCount" in usage:
                add("text_output", max(0, usage["candidatesTokenCount"] - image_tokens), rates["text_output"])
            else:
                complete = False
                notes.append("Text output count unavailable; subtotal excludes unknown text output.")

        add("thinking", usage.get("thoughtsTokenCount", 0), rates["text_output"])
        if usage.get("toolUsePromptTokenCount", 0):
            complete = False
            notes.append("Unexpected tool usage not priced by this app.")

    subtotal = round(sum(pieces.values()), 8)
    base.update(
        breakdown_usd=pieces, known_subtotal_usd=subtotal if pieces else None,
        estimated_usd=subtotal if complete else None,
        status="estimated" if complete else "partial",
        notes=notes,
    )
    return base