import os
import re


class GenerationError(RuntimeError):
    pass


def _safe_text(value, limit=1200):
    if value is None:
        return ""

    text = str(value)

    # Hide configured credentials if they appear in an error.
    for name in (
        "OPENAI_API_KEY",
        "GOOGLE_API_KEY",
        "GEMINI_API_KEY",
        "APP_PASSWORD",
    ):
        secret = os.getenv(name, "")
        if secret:
            text = text.replace(secret, "[REDACTED]")

    text = re.sub(
        r"\bsk-[A-Za-z0-9_-]+",
        "[REDACTED_API_KEY]",
        text,
    )

    return text[:limit]


def check_response(response):
    if response.is_success:
        return

    status = response.status_code

    try:
        body = response.json()
    except ValueError:
        body = {}

    error = body.get("error", {}) if isinstance(body, dict) else {}

    if not isinstance(error, dict):
        error = {"message": str(error)}

    message = _safe_text(error.get("message"))
    parameter = _safe_text(error.get("param"), limit=150)
    error_code = _safe_text(error.get("code"), limit=150)
    request_id = _safe_text(
        response.headers.get("x-request-id"),
        limit=150,
    )

    parts = [f"Provider request failed (HTTP {status})."]

    if message:
        parts.append(f"Reason: {message}")
    if parameter:
        parts.append(f"Parameter: {parameter}")
    if error_code:
        parts.append(f"Error code: {error_code}")
    if request_id:
        parts.append(f"Request ID: {request_id}")

    if not message:
        parts.append(
            "The provider did not return a readable error message."
        )

    parts.append("No automatic retry was made.")

    raise GenerationError("\n\n".join(parts))