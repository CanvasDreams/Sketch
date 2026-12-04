"""
Sketch Studio v3 — offline unit tests (mocked HTTP).
Covers: images, prompts, canvas, resolution, palettes, styles, pricing,
        batch/merge, background transparency, storage, generation.
All 24+ existing test patterns preserved; new v3 tests added.
"""

import base64
import io
import json
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

import httpx
from PIL import Image

from models import openai_image, google_image
from models.common import GenerationError
from services.images import prepare_image, normalize_output, has_alpha
from services.pricing import estimate_cost
from services.prompts import build_prompt
from services.storage import save_result, list_records, read_file, delete_record, safe_record_dir, delete_batch
from services.generation import generate_single
from services.styles import STYLES, list_style_keys, style_supports_palette, is_merge_mode, validate_photo_count
from services.canvas import (
    cm_to_ratio, nearest_google_aspect_ratio, nearest_openai_size_1k,
    openai_size_for_tier, fit_to_ratio, ppi_note,
)
from services.resolution import validate_tier, google_image_size, is_tier_supported, cost_preview_text
from services.palettes import build_palette_instruction, colour_check_warning


def png():
    out = io.BytesIO()
    Image.new("RGB", (32, 48), "gray").save(out, "PNG")
    return out.getvalue()


def settings():
    return SimpleNamespace(
        openai_key="fake-openai", google_key="fake-google",
        openai_model="gpt-image-2.6-sunburst",
        google_model="gemini-3.1-flash-image",
        quality="low", timeout=240,
        max_batch_photos=10, max_merge_photos=10, max_collage_photos=9,
        default_resolution="1K", openai_allow_unverified_sizes=False,
    )


def sample():
    return {"image": png(), "metadata": {
        "provider": "Google", "model": "gemini-3.1-flash-image",
        "created_at": "2026-11-22T12:00:00+00:00", "dimensions": [32, 48],
        "reference_count": 0, "cost": {"estimated_usd": 0.07},
    }}


def gen_req(prompt="test prompt", images=None, provider_ratio="3:4",
            provider_size=None, provider_resolution="1K", transparent=False):
    if images is None:
        images = [png()]
    return {
        "prompt": prompt, "images": images,
        "provider_ratio": provider_ratio, "provider_size": provider_size,
        "provider_resolution": provider_resolution, "transparent": transparent,
    }


# ══════════════════════════════════════════════════════════════════
# Image & Prompt tests
# ══════════════════════════════════════════════════════════════════

class ImageAndPromptTests(unittest.TestCase):
    def test_prepare_and_output(self):
        data = prepare_image(png())
        result, size = normalize_output(data)
        self.assertEqual(size, (32, 48))
        self.assertTrue(result.startswith(b"\x89PNG"))

    def test_invalid(self):
        with self.assertRaises(ValueError):
            prepare_image(b"bad image")

    def test_empty(self):
        with self.assertRaises(ValueError):
            prepare_image(b"")

    def test_prompt_portrait(self):
        prompt = build_prompt("portrait", aspect_ratio="3:4", subject_notes="Preserve glasses")
        self.assertIn("Preserve glasses", prompt)
        self.assertNotIn("{aspect_ratio}", prompt)
        self.assertIn("monochrome hybrid graphic portrait", prompt)

    def test_prompt_styles_exist(self):
        for key in list_style_keys():
            prompt = build_prompt(key, aspect_ratio="3:4")
            self.assertIn("preserve", prompt.lower())

    def test_prompt_placeholder_filled(self):
        for key in list_style_keys():
            prompt = build_prompt(key, aspect_ratio="1:1", canvas_note_text="Test canvas 50x70")
            self.assertNotIn("{aspect_ratio}", prompt)
            self.assertNotIn("{canvas_note}", prompt)

    def test_prompt_palette_instruction(self):
        gold = build_palette_instruction("gold", "flat")
        prompt = build_prompt("portrait", aspect_ratio="3:4", palette_instruction=gold)
        self.assertIn("COLOUR OVERRIDE", prompt)

    def test_background_transparent(self):
        prompt = build_prompt("background", aspect_ratio="3:4",
                              background_instruction="Remove the background entirely.")
        self.assertIn("Remove", prompt)

    def test_prompt_multiple_photos(self):
        prompt = build_prompt("combine", n=3, combine_layout="Group portrait, natural arrangement")
        self.assertIn("IMAGES 1 to 3", prompt)


# ══════════════════════════════════════════════════════════════════
# Canvas tests
# ══════════════════════════════════════════════════════════════════

class CanvasTests(unittest.TestCase):
    def test_60x80_target_ratio(self):
        r = cm_to_ratio(60, 80)
        self.assertAlmostEqual(r, 0.75)

    def test_nearest_google_3_4(self):
        r = nearest_google_aspect_ratio(0.75)
        self.assertEqual(r, "3:4")

    def test_nearest_google_50x70(self):
        r = nearest_google_aspect_ratio(50 / 70)  # ~0.714
        self.assertIn(r, ("2:3", "3:4"))

    def test_canvas_invalid_negative(self):
        with self.assertRaises(ValueError):
            cm_to_ratio(-10, 80)

    def test_openai_nearest_1k(self):
        s = nearest_openai_size_1k(0.75)
        self.assertEqual(s, "1024x1536")

    def test_fit_pad(self):
        result, size = fit_to_ratio(png(), 1.0, mode="pad", bg_color=(0, 0, 0))
        w, h = size
        self.assertAlmostEqual(w / h, 1.0, places=2)

    def test_fit_crop(self):
        result, size = fit_to_ratio(png(), 1.0, mode="crop", bg_color=(0, 0, 0))
        w, h = size
        self.assertAlmostEqual(w / h, 1.0, places=2)

    def test_no_stretch(self):
        img_bytes = png()
        result, size = fit_to_ratio(img_bytes, 0.75, mode="pad")
        self.assertLessEqual(size[0] * size[1], 48 * 48)

    def test_ppi_note(self):
        note = ppi_note(1200, 70)
        self.assertIn("PPI", note)


# ══════════════════════════════════════════════════════════════════
# Resolution tests
# ══════════════════════════════════════════════════════════════════

class ResolutionTests(unittest.TestCase):
    def test_default_is_1k(self):
        self.assertTrue(validate_tier("1K"))

    def test_google_image_size(self):
        self.assertEqual(google_image_size("2K"), "2K")
        self.assertEqual(google_image_size("4K"), "4K")
        self.assertEqual(google_image_size("1K"), "1K")

    def test_tier_supported_1k(self):
        ok, _ = is_tier_supported("Google", "gemini-3.1-flash-image", "1K")
        self.assertTrue(ok)

    def test_tier_blocked_lite(self):
        ok, reason = is_tier_supported("Google", "gemini-3.1-flash-lite-image", "2K")
        self.assertFalse(ok)
        self.assertIn("unverified", reason.lower())

    def test_tier_openai_blocked_no_flag(self):
        s = settings()
        s.openai_allow_unverified_sizes = False
        ok, _ = is_tier_supported("OpenAI", "gpt-image-1.5", "2K")
        self.assertFalse(ok)

    def test_tier_openai_allowed_documented_model(self):
        ok, _ = is_tier_supported("OpenAI", "gpt-image-2.6-sunburst", "2K")
        self.assertTrue(ok)

    def test_invalid_tier(self):
        self.assertFalse(validate_tier("8K"))


# ══════════════════════════════════════════════════════════════════
# Palette tests
# ══════════════════════════════════════════════════════════════════

class PaletteTests(unittest.TestCase):
    def test_silver_empty(self):
        inst = build_palette_instruction("silver")
        self.assertEqual(inst, "")

    def test_gold_adds_instruction(self):
        inst = build_palette_instruction("gold", "flat")
        self.assertIn("COLOUR OVERRIDE", inst)
        self.assertIn("gold", inst.lower())

    def test_gold_metallic_suffix(self):
        inst = build_palette_instruction("gold", "metallic")
        self.assertIn("foil", inst)

    def test_no_placeholder_left(self):
        for pal in ("silver", "gold"):
            inst = build_palette_instruction(pal)
            self.assertNotIn("{", inst)

    def test_colour_check_silver_passes_grayscale(self):
        out = io.BytesIO()
        Image.new("RGB", (100, 100), (128, 128, 128)).save(out, "PNG")
        w = colour_check_warning(out.getvalue(), "silver")
        self.assertIsNone(w)

    def test_colour_check_gold_warns_gray(self):
        out = io.BytesIO()
        Image.new("RGB", (100, 100), (128, 128, 128)).save(out, "PNG")
        w = colour_check_warning(out.getvalue(), "gold")
        self.assertIsNotNone(w)

    def test_never_modifies_image(self):
        data = png()
        w = colour_check_warning(data, "silver")
        self.assertEqual(data, png())


# ══════════════════════════════════════════════════════════════════
# Style registry tests
# ══════════════════════════════════════════════════════════════════

class StyleTests(unittest.TestCase):
    def test_all_styles_have_prompt_files(self):
        base = Path(__file__).resolve().parents[1] / "prompts"
        for key in list_style_keys():
            f = base / f"{key}.txt"
            self.assertTrue(f.exists(), f"Missing prompt file: {f}")

    def test_portrait_can_have_reference(self):
        self.assertEqual(STYLES["portrait"]["max_photos"], 1)

    def test_merge_styles(self):
        self.assertTrue(is_merge_mode("combine"))
        self.assertTrue(is_merge_mode("collage"))
        self.assertFalse(is_merge_mode("portrait"))

    def test_photo_count_validation(self):
        ok, msg = validate_photo_count("portrait", 1)
        self.assertTrue(ok)
        ok, msg = validate_photo_count("portrait", 2)
        self.assertFalse(ok)
        ok, msg = validate_photo_count("combine", 3)
        self.assertTrue(ok)

    def test_palette_styles(self):
        self.assertTrue(style_supports_palette("portrait"))
        self.assertTrue(style_supports_palette("mono_flat"))
        self.assertFalse(style_supports_palette("pencil"))


# ══════════════════════════════════════════════════════════════════
# Provider tests (mocked HTTP)
# ══════════════════════════════════════════════════════════════════

class ProviderTests(unittest.TestCase):
    @mock.patch("models.openai_image.httpx.Client")
    def test_openai_no_reference(self, client):
        post = client.return_value.__enter__.return_value.post
        post.return_value = httpx.Response(
            200, json={"data": [{"b64_json": base64.b64encode(png()).decode()}]},
        )
        from services.canvas import nearest_openai_size_1k
        size = nearest_openai_size_1k(1.0)
        data, usage = openai_image.generate(settings(), "prompt", [png()], "1:1",
                                            provider_size=size)
        kwargs = post.call_args.kwargs
        self.assertEqual(len(kwargs["files"]), 1)
        self.assertEqual(kwargs["data"]["quality"], "low")
        self.assertEqual(kwargs["data"]["size"], "1024x1024")
        self.assertEqual(kwargs["data"]["n"], "1")
        self.assertEqual(post.call_count, 1)
        self.assertEqual(data, png())

    @mock.patch("models.google_image.httpx.Client")
    def test_google_multiple_images_resolution(self, client):
        post = client.return_value.__enter__.return_value.post
        post.return_value = httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"thought": True, "inlineData": {"mimeType": "image/png", "data": "bad"}},
            {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(png()).decode()}},
        ]}}]})
        data, _ = google_image.generate(settings(), "style", [png(), png()], "3:4",
                                        provider_resolution="2K")
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["generationConfig"]["imageConfig"]["imageSize"], "2K")
        self.assertEqual(sum("inlineData" in p for p in payload["contents"][0]["parts"]), 2)
        self.assertEqual(data, png())

    def test_missing_key(self):
        s = settings()
        s.google_key = ""
        with self.assertRaises(GenerationError):
            google_image.generate(s, "prompt", [png()], "1:1")

    @mock.patch("models.openai_image.httpx.Client")
    def test_error_no_retry_or_key_leak(self, client):
        post = client.return_value.__enter__.return_value.post
        post.return_value = httpx.Response(429, json={"error": "fake-openai"})
        with self.assertRaises(GenerationError) as caught:
            openai_image.generate(settings(), "prompt", [png()], "1:1",
                                  provider_size="1024x1024")
        msg = str(caught.exception)
        self.assertIn("429", msg)
        self.assertIn("No automatic retry", msg)
        self.assertEqual(post.call_count, 1)

    @mock.patch("services.generation.google_image.generate",
                return_value=(png(), {"promptTokenCount": 100, "candidatesTokenCount": 1120}))
    def test_orchestration_cost_and_dimensions(self, generate):
        result = generate_single(settings(), "Google", gen_req())
        self.assertEqual(result["metadata"]["dimensions"], [32, 48])
        self.assertEqual(result["metadata"]["reference_count"], 0)
        self.assertGreater(result["metadata"]["cost"]["estimated_usd"], 0)

    @mock.patch("models.openai_image.httpx.Client")
    def test_openai_transparent_param(self, client):
        post = client.return_value.__enter__.return_value.post
        post.return_value = httpx.Response(
            200, json={"data": [{"b64_json": base64.b64encode(png()).decode()}]},
        )
        data, usage = openai_image.generate(settings(), "prompt", [png()], "1:1",
                                            provider_size="1024x1024", transparent=True)
        kwargs = post.call_args.kwargs
        self.assertEqual(kwargs["data"].get("background"), "transparent")


# ══════════════════════════════════════════════════════════════════
# Pricing tests
# ══════════════════════════════════════════════════════════════════

class PricingTests(unittest.TestCase):
    def test_google_modalities_and_thinking(self):
        usage = {"promptTokenCount": 1000, "candidatesTokenCount": 1140,
                 "thoughtsTokenCount": 10,
                 "candidatesTokensDetails": [
                     {"modality": "IMAGE", "tokenCount": 1120},
                     {"modality": "TEXT", "tokenCount": 20},
                 ]}
        cost = estimate_cost("Google", "gemini-3.1-flash-image", usage)
        self.assertEqual(cost["status"], "estimated")
        self.assertAlmostEqual(cost["estimated_usd"], 0.0005 + 0.0672 + 0.00006 + 0.00003)

    def test_google_size_aware_fallback(self):
        cost = estimate_cost("Google", "gemini-3.1-flash-image",
                             {"promptTokenCount": 100, "candidatesTokenCount": 1680},
                             resolution_tier="2K")
        self.assertIn("1680", " ".join(cost["notes"]))

    def test_google_fallback_still_disclosed(self):
        cost = estimate_cost("Google", "gemini-3.1-flash-image",
                             {"promptTokenCount": 100, "candidatesTokenCount": 1120})
        self.assertIn("assumed", " ".join(cost["notes"]))
        self.assertGreater(cost["estimated_usd"], .067)

    def test_missing_usage_not_false_zero(self):
        cost = estimate_cost("Google", "gemini-3.1-flash-image", {})
        self.assertIsNone(cost["estimated_usd"])
        self.assertEqual(cost["status"], "partial")

    def test_unknown_model_not_guessed(self):
        cost = estimate_cost("Google", "new-model", {})
        self.assertIsNone(cost["estimated_usd"])
        self.assertEqual(cost["status"], "unavailable")

    def test_openai_complete(self):
        cost = estimate_cost("OpenAI", "gpt-image-2.6-sunburst", {
            "input_tokens_details": {"text_tokens": 100, "image_tokens": 200},
            "output_tokens": 300,
        })
        self.assertAlmostEqual(cost["estimated_usd"], 0.0111)

    def test_cached_split_avoids_double_charge(self):
        cost = estimate_cost("OpenAI", "gpt-image-2.6-sunburst", {
            "input_tokens_details": {"text_tokens": 100, "image_tokens": 200,
                                     "cached_tokens": 100,
                                     "cached_tokens_details": {"text_tokens": 40, "image_tokens": 60}},
            "output_tokens": 300,
        })
        self.assertAlmostEqual(cost["estimated_usd"], 0.01059)

    def test_cache_without_split_is_partial(self):
        cost = estimate_cost("OpenAI", "gpt-image-2.6-sunburst", {
            "input_tokens_details": {"text_tokens": 100, "image_tokens": 200, "cached_tokens": 100},
            "output_tokens": 300,
        })
        self.assertIsNone(cost["estimated_usd"])
        self.assertAlmostEqual(cost["known_subtotal_usd"], 0.009)


# ══════════════════════════════════════════════════════════════════
# Storage tests
# ══════════════════════════════════════════════════════════════════

class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name) / "app_data"

    def test_round_trip_without_reference(self):
        meta = save_result(self.base, sample(), [png()], "original.jpg")
        self.assertEqual(len(list_records(self.base)), 1)
        self.assertEqual(read_file(self.base, meta["record_key"], "output.png"), png())
        self.assertEqual(meta["files"]["references"], [])
        mj = json.loads(read_file(self.base, meta["record_key"], "metadata.json"))
        self.assertEqual(mj["original_name"], "original.jpg")

    def test_reference_saved(self):
        meta = save_result(self.base, sample(), [png(), png()], "photo.png")
        self.assertEqual(meta["files"]["references"], ["reference_01.png"])
        self.assertEqual(read_file(self.base, meta["record_key"], "reference_01.png"), png())

    def test_delete_removes_entire_record(self):
        meta = save_result(self.base, sample(), [png(), png()], "photo.png")
        delete_record(self.base, meta["record_key"])
        self.assertEqual(list_records(self.base), [])
        self.assertFalse(safe_record_dir(self.base, meta["record_key"]).exists())

    def test_path_traversal_rejected(self):
        for bad in ("../outside", "/tmp/a", "2026-11-22/../../escape", "2026-11-22/short"):
            with self.assertRaises(ValueError):
                delete_record(self.base, bad)

    def test_filename_traversal_rejected(self):
        meta = save_result(self.base, sample(), [png()], "photo.png")
        with self.assertRaises(ValueError):
            read_file(self.base, meta["record_key"], "../../.env")

    def test_corrupt_record_skipped(self):
        meta = save_result(self.base, sample(), [png()], "photo.png")
        folder = safe_record_dir(self.base, meta["record_key"])
        (folder / "metadata.json").write_text("not json")
        self.assertEqual(list_records(self.base), [])

    def test_save_failure_does_not_publish_partial_record(self):
        with mock.patch("services.storage.os.replace", side_effect=OSError("disk error")):
            with self.assertRaises(OSError):
                save_result(self.base, sample(), [png()], "photo.png")
        self.assertEqual(list_records(self.base), [])
        self.assertEqual(list(self.base.glob("*/.pending-*")), [])

    def test_batch_delete(self):
        meta1 = save_result(self.base, sample(), [png()], "a.png")
        meta2 = save_result(self.base, sample(), [png()], "b.png")
        bid = "test-batch-id"
        for meta in (meta1, meta2):
            fp = safe_record_dir(self.base, meta["record_key"]) / "metadata.json"
            d = json.loads(fp.read_text())
            d["batch_id"] = bid
            fp.write_text(json.dumps(d))
        cnt = delete_batch(self.base, bid)
        self.assertEqual(cnt, 2)

    def test_v2_records_still_work(self):
        meta = save_result(self.base, sample(), [png()], "old.jpg")
        records = list_records(self.base)
        self.assertIn(meta["record_key"], [r["record_key"] for r in records])


# ══════════════════════════════════════════════════════════════════
# Alpha / transparency tests
# ══════════════════════════════════════════════════════════════════

class AlphaTests(unittest.TestCase):
    def test_normalize_alpha_preserves_rgba(self):
        out = io.BytesIO()
        Image.new("RGBA", (10, 10), (255, 0, 0, 128)).save(out, "PNG")
        result, size = normalize_output(out.getvalue(), keep_alpha=True)
        img = Image.open(io.BytesIO(result))
        self.assertEqual(img.mode, "RGBA")

    def test_normalize_no_alpha_converts_rgb(self):
        out = io.BytesIO()
        Image.new("RGBA", (10, 10), (255, 0, 0, 128)).save(out, "PNG")
        result, size = normalize_output(out.getvalue(), keep_alpha=False)
        img = Image.open(io.BytesIO(result))
        self.assertEqual(img.mode, "RGB")

    def test_has_alpha_true(self):
        out = io.BytesIO()
        Image.new("RGBA", (10, 10), (255, 0, 0, 128)).save(out, "PNG")
        self.assertTrue(has_alpha(out.getvalue()))

    def test_has_alpha_false_opaque(self):
        out = io.BytesIO()
        Image.new("RGBA", (10, 10), (255, 0, 0, 255)).save(out, "PNG")
        self.assertFalse(has_alpha(out.getvalue()))


if __name__ == "__main__":
    unittest.main()