"""
Configuration for Sketch Studio v3.
Loads settings from .env file with defaults.
"""

import os
from pathlib import Path
from dataclasses import dataclass
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    openai_key: str
    google_key: str
    openai_model: str
    google_model: str
    quality: str
    timeout: float
    password: str
    require_password: bool
    data_dir: Path
    max_batch_photos: int
    max_merge_photos: int
    max_collage_photos: int
    default_resolution: str
    openai_allow_unverified_sizes: bool


def get_settings():
    quality = os.getenv("OPENAI_QUALITY", "low").lower()
    if quality not in {"low", "medium", "high"}:
        raise ValueError("OPENAI_QUALITY must be low, medium or high.")

    # Resolution: check DEFAULT_OUTPUT_RESOLUTION first, fall back to GOOGLE_IMAGE_SIZE
    resolution = os.getenv("DEFAULT_OUTPUT_RESOLUTION") or os.getenv("GOOGLE_IMAGE_SIZE", "1K")
    if resolution not in {"1K", "2K", "4K"}:
        raise ValueError("DEFAULT_OUTPUT_RESOLUTION must be 1K, 2K or 4K.")

    data_dir = Path(os.getenv("APP_DATA_DIR", "app_data"))
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir

    return Settings(
        os.getenv("OPENAI_API_KEY", "").strip(),
        (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY", "")).strip(),
        os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-1.5").strip(),
        os.getenv("GOOGLE_IMAGE_MODEL", "gemini-3.1-flash-image").strip(),
        quality,
        float(os.getenv("REQUEST_TIMEOUT_SECONDS", "240")),
        os.getenv("APP_PASSWORD", ""),
        os.getenv("REQUIRE_PASSWORD", "false").lower() in {"true", "1", "yes"},
        data_dir.resolve(),
        int(os.getenv("MAX_BATCH_PHOTOS", "10")),
        int(os.getenv("MAX_MERGE_PHOTOS", "10")),
        int(os.getenv("MAX_COLLAGE_PHOTOS", "9")),
        resolution,
        os.getenv("OPENAI_ALLOW_UNVERIFIED_SIZES", "false").lower() in {"true", "1", "yes"},
    )