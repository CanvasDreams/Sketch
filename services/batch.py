"""
Batch processing for Sketch Studio v3.
Handles sequential per-photo generation and merge/collage single-request generation.
"""

import time
from uuid import uuid4

from models.common import GenerationError
from services.images import prepare_image
from services.prompts import build_prompt
from services.generation import generate_single
from services.canvas import fit_to_ratio
from services.frame import apply_frame_extension


def process_batch(settings, provider, style_key, photos, refs, style_info,
                  canvas_info, resolution, palette_instruction,
                  background_instruction, style_options, custom_prompt=None,
                  frame_config=None):
    """
    Process a batch of photos sequentially for per_photo styles.
    Returns a list of result dicts with success/error status.
    Failed items do NOT stop the rest; no auto-retry.

    If *custom_prompt* is provided (non-empty string) it is used directly
    instead of calling build_prompt().
    """
    batch_id = uuid4().hex
    results = []
    style_def = style_info

    for i, photo in enumerate(photos):
        photo_bytes = photo.getvalue() if hasattr(photo, "getvalue") else photo
        photo_name = getattr(photo, "name", f"photo_{i+1}")

        try:
            inputs = [prepare_image(photo_bytes)]
            for ref in refs:
                ref_bytes = ref.getvalue() if hasattr(ref, "getvalue") else ref
                inputs.append(prepare_image(ref_bytes))

            if custom_prompt:
                prompt = custom_prompt
            else:
                prompt = build_prompt(
                    style_key,
                    aspect_ratio=canvas_info.get("provider_ratio") or "3:4",
                    target_ratio=canvas_info.get("target_ratio", 0.75),
                    canvas_note_text=canvas_info.get("canvas_note", ""),
                    palette_instruction=palette_instruction,
                    subject_notes=canvas_info.get("notes", ""),
                    background_instruction=background_instruction,
                    painting_style=style_options.get("painting_style", ""),
                    caricature_level=style_options.get("caricature_level", "medium"),
                    collage_layout=style_options.get("collage_layout", ""),
                    collage_gap=style_options.get("collage_gap", ""),
                    collage_background=style_options.get("collage_background", ""),
                    combine_layout=style_options.get("combine_layout", ""),
                    n=1,
                    index=i + 1,
                )

            gen_request = {
                "prompt": prompt,
                "images": inputs,
                "provider_ratio": canvas_info.get("provider_ratio") or "3:4",
                "provider_size": canvas_info.get("provider_size"),
                "provider_resolution": resolution,
                "transparent": canvas_info.get("transparent", False),
            }

            result = generate_single(settings, provider, gen_request)

            # Apply fit_to_ratio if needed
            target_ratio = canvas_info.get("target_ratio")
            fit_mode = canvas_info.get("fit_mode", "pad")
            bg = (0, 0, 0) if style_key in ("portrait", "mono_flat") else (255, 255, 255)
            if target_ratio and abs(
                target_ratio - (result["metadata"]["dimensions"][0] / max(result["metadata"]["dimensions"][1], 1))
            ) > 0.001:
                fitted, size = fit_to_ratio(result["image"], target_ratio, fit_mode, bg)
                result["image"] = fitted
                result["metadata"]["dimensions"] = list(size)
                result["metadata"]["fit_applied"] = fit_mode

            # Always save original so client can adjust/add frame after generation
            result["original_image"] = result["image"]

            # Apply frame extension if enabled
            if frame_config and frame_config.get("enabled"):
                try:
                    framed, new_size = apply_frame_extension(
                        result["image"],
                        canvas_info.get("width_cm", 50),
                        canvas_info.get("height_cm", 70),
                        outer_width_cm=frame_config.get("outer_width_cm", 2.0),
                        inner_width_cm=frame_config.get("inner_width_cm", 3.0),
                        outer_color=tuple(frame_config.get("outer_color", [192, 192, 192])),
                        inner_color=tuple(frame_config.get("inner_color", [0, 0, 0])),
                        logo_bytes=frame_config.get("logo_bytes"),
                    )
                    result["image"] = framed
                    result["metadata"]["dimensions"] = list(new_size)
                    result["metadata"]["frame_applied"] = True
                    result["metadata"]["outer_width_cm"] = frame_config.get("outer_width_cm", 2.0)
                    result["metadata"]["inner_width_cm"] = frame_config.get("inner_width_cm", 3.0)
                    result["metadata"]["outer_color"] = frame_config.get("outer_color", [192, 192, 192])
                    result["metadata"]["inner_color"] = frame_config.get("inner_color", [0, 0, 0])
                except (ValueError, OSError) as exc:
                    result["metadata"]["frame_applied"] = False
                    result["metadata"]["frame_error"] = str(exc)

            meta = result["metadata"]
            meta["batch_id"] = batch_id
            meta["batch_index"] = i
            meta["photo_name"] = photo_name
            meta["style"] = style_key
            meta["style_label"] = style_def["label"]
            meta["palette"] = canvas_info.get("palette", "silver")
            meta["finish"] = canvas_info.get("finish", "flat")
            meta["canvas"] = {
                "width_cm": canvas_info.get("width_cm"),
                "height_cm": canvas_info.get("height_cm"),
                "orientation": canvas_info.get("orientation", "portrait"),
                "target_ratio": target_ratio,
                "provider_ratio": canvas_info.get("provider_ratio"),
                "provider_size": canvas_info.get("provider_size"),
                "fit": fit_mode,
            }
            meta["resolution_tier"] = resolution
            meta["inputs"] = {"photo_count": len(photos), "reference_count": len(refs)}
            meta["schema_version"] = 3

            results.append({
                "image": result["image"],
                "metadata": meta,
                "success": True,
                "error": None,
                "photo_index": i,
                "photo_name": photo_name,
            })
        except (GenerationError, ValueError) as exc:
            results.append({
                "image": None,
                "metadata": None,
                "success": False,
                "error": str(exc),
                "photo_index": i,
                "photo_name": photo_name,
            })
        except Exception as exc:
            results.append({
                "image": None,
                "metadata": None,
                "success": False,
                "error": f"Unexpected error: {exc}",
                "photo_index": i,
                "photo_name": photo_name,
            })

    return results


def process_merge(settings, provider, style_key, photos, refs, style_info,
                  canvas_info, resolution, palette_instruction,
                  background_instruction, style_options, custom_prompt=None,
                  frame_config=None):
    """
    Process all photos in ONE request (merge/collage styles).
    Returns a single result dict.

    If *custom_prompt* is provided (non-empty string) it is used directly
    instead of calling build_prompt().
    """
    batch_id = uuid4().hex

    try:
        inputs = []
        for photo in photos:
            photo_bytes = photo.getvalue() if hasattr(photo, "getvalue") else photo
            inputs.append(prepare_image(photo_bytes))
        for ref in refs:
            ref_bytes = ref.getvalue() if hasattr(ref, "getvalue") else ref
            inputs.append(prepare_image(ref_bytes))

        n_photos = len(photos)

        if custom_prompt:
            prompt = custom_prompt
        else:
            prompt = build_prompt(
                style_key,
                aspect_ratio=canvas_info.get("provider_ratio") or "3:4",
                target_ratio=canvas_info.get("target_ratio", 0.75),
                canvas_note_text=canvas_info.get("canvas_note", ""),
                palette_instruction=palette_instruction,
                subject_notes=canvas_info.get("notes", ""),
                background_instruction=background_instruction,
                painting_style=style_options.get("painting_style", ""),
                caricature_level=style_options.get("caricature_level", "medium"),
                collage_layout=style_options.get("collage_layout", "Auto"),
                collage_gap=style_options.get("collage_gap", "Small"),
                collage_background=style_options.get("collage_background", "White"),
                combine_layout=style_options.get("combine_layout", "Group portrait, natural arrangement"),
                n=n_photos,
                index=0,
            )

        gen_request = {
            "prompt": prompt,
            "images": inputs,
            "provider_ratio": canvas_info.get("provider_ratio") or "3:4",
            "provider_size": canvas_info.get("provider_size"),
            "provider_resolution": resolution,
            "transparent": canvas_info.get("transparent", False),
        }

        result = generate_single(settings, provider, gen_request)

        target_ratio = canvas_info.get("target_ratio")
        fit_mode = canvas_info.get("fit_mode", "crop")
        bg = (0, 0, 0) if style_key in ("portrait", "mono_flat") else (255, 255, 255)
        if target_ratio and abs(
            target_ratio - (result["metadata"]["dimensions"][0] / max(result["metadata"]["dimensions"][1], 1))
        ) > 0.001:
            fitted, size = fit_to_ratio(result["image"], target_ratio, fit_mode, bg)
            result["image"] = fitted
            result["metadata"]["dimensions"] = list(size)
            result["metadata"]["fit_applied"] = fit_mode

        # Always save original so client can adjust/add frame after generation
        result["original_image"] = result["image"]

        # Apply frame extension if enabled
        if frame_config and frame_config.get("enabled"):
            try:
                framed, new_size = apply_frame_extension(
                    result["image"],
                    canvas_info.get("width_cm", 50),
                    canvas_info.get("height_cm", 70),
                    frame_width_cm=frame_config.get("frame_width_cm", 5.0),
                    fill_mode=frame_config.get("fill_mode", "color"),
                    fill_color=tuple(frame_config.get("fill_color", [192, 192, 192])),
                )
                result["image"] = framed
                result["metadata"]["dimensions"] = list(new_size)
                result["metadata"]["frame_applied"] = True
                result["metadata"]["frame_width_cm"] = frame_config.get("frame_width_cm", 5.0)
                result["metadata"]["frame_fill_mode"] = frame_config.get("fill_mode", "color")
                result["metadata"]["frame_fill_color"] = frame_config.get("fill_color", [192, 192, 192])
            except (ValueError, OSError) as exc:
                result["metadata"]["frame_applied"] = False
                result["metadata"]["frame_error"] = str(exc)

        meta = result["metadata"]
        meta["batch_id"] = batch_id
        meta["batch_index"] = 0
        meta["photo_name"] = f"{n_photos} photos merged"
        meta["style"] = style_key
        meta["style_label"] = style_info["label"]
        meta["palette"] = canvas_info.get("palette", "silver")
        meta["finish"] = canvas_info.get("finish", "flat")
        meta["canvas"] = {
            "width_cm": canvas_info.get("width_cm"),
            "height_cm": canvas_info.get("height_cm"),
            "orientation": canvas_info.get("orientation", "portrait"),
            "target_ratio": target_ratio,
            "provider_ratio": canvas_info.get("provider_ratio"),
            "provider_size": canvas_info.get("provider_size"),
            "fit": fit_mode,
        }
        meta["resolution_tier"] = resolution
        meta["inputs"] = {"photo_count": n_photos, "reference_count": len(refs)}
        meta["schema_version"] = 3
        meta["style_options"] = style_options

        return {
            "image": result["image"],
            "metadata": meta,
            "success": True,
            "error": None,
        }
    except (GenerationError, ValueError) as exc:
        return {
            "image": None,
            "metadata": None,
            "success": False,
            "error": str(exc),
        }
    except Exception as exc:
        return {
            "image": None,
            "metadata": None,
            "success": False,
            "error": f"Unexpected error: {exc}",
        }