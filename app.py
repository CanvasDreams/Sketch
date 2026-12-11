"""
Sketch Studio v3 — Streamlit application.
All new features: multiple photos, 9 art styles, canvas/palette/resolution controls.
"""

import io
import json
import time
import zipfile
from datetime import date
from pathlib import Path

import streamlit as st

from config import get_settings
from models.common import GenerationError
from services.auth import authenticate
from services.images import prepare_image, has_alpha
from services.prompts import build_prompt, load_custom_prompt, save_custom_prompt, reset_custom_prompt
from services.generation import generate_single, generate_edit
from services.storage import save_result, list_records, read_file, delete_record, delete_batch
from services.ui import render_result
from services.styles import STYLES, list_style_keys, style_supports_palette, is_merge_mode, validate_photo_count
from services.canvas import (
    cm_to_ratio, nearest_google_aspect_ratio, nearest_openai_size_1k,
    openai_size_for_tier, fit_to_ratio, ppi_note, default_canvas, canvas_note,
)
from services.resolution import (
    validate_tier, google_image_size, is_tier_supported, cost_preview_text,
)
from services.palettes import build_palette_instruction, colour_check_warning
from services.batch import process_batch, process_merge
from services.frame import apply_frame_extension
from services import pricing as pricing_module

# ── Page setup ──────────────────────────────────────────────────────
st.set_page_config(page_title="Sketch Studio v3", layout="wide")
try:
    settings = get_settings()
except ValueError as exc:
    st.error(str(exc))
    st.stop()

authenticate(settings)

st.markdown(
    "<style>.block-container{max-width:1400px;padding-top:2rem}"
    "div.stButton>button{border-radius:9px}</style>",
    unsafe_allow_html=True,
)
st.title("🎨 Sketch Studio v3")
st.caption("9 art styles · batch processing · canvas controls · resolution options")

# ── Load pricing data for cost preview ────────────────────────
try:
    pricing_data = json.loads(pricing_module.PRICING_PATH.read_text(encoding="utf-8"))
except Exception:
    pricing_data = {}

# ── Sidebar controls ────────────────────────────────────────────────
with st.sidebar:
    st.header("Studio settings")

    # 1. Art style
    style_keys = list_style_keys()
    style_key = st.selectbox("Art style", style_keys,
                             format_func=lambda k: STYLES[k]["label"])
    style_info = STYLES[style_key]
    merge_mode = is_merge_mode(style_key)

    # 2. Image model
    model_label = st.selectbox(
        "Image model",
        ["Google Nano Banana 2", "OpenAI GPT Image"],
    )
    provider = "OpenAI" if model_label.startswith("OpenAI") else "Google"
    model = settings.openai_model if provider == "OpenAI" else settings.google_model
    st.caption(model)

    # 3. Output resolution
    resolution_tiers = ["1K", "2K", "4K"]
    default_tier = (
        settings.default_resolution
        if settings.default_resolution in resolution_tiers
        else "1K"
    )
    resolution = st.selectbox(
        "Output resolution",
        resolution_tiers,
        index=resolution_tiers.index(default_tier),
    )
    supported, reason = is_tier_supported(provider, model, resolution)
    if not supported:
        st.warning(reason)
        resolution = "1K"

    # 4. Canvas controls
    st.subheader("Canvas")
    canvas_presets = {
        "60 × 80 cm (default)": (60.0, 80.0),
        "50 × 70 cm": (50.0, 70.0),
        "70 × 100 cm": (70.0, 100.0),
        "100 × 100 cm": (100.0, 100.0),
        "100 × 120 cm": (100.0, 120.0),
        "100 × 140 cm": (100.0, 140.0),
        "Custom": (None, None),
    }
    preset_label = st.selectbox("Canvas preset", list(canvas_presets.keys()))
    if preset_label == "Custom":
        col_w, col_h = st.columns(2)
        with col_w:
            w_cm = st.number_input("Width (cm)", 10.0, 300.0, 60.0, 1.0)
        with col_h:
            h_cm = st.number_input("Height (cm)", 10.0, 300.0, 80.0, 1.0)
    else:
        w_cm, h_cm = canvas_presets[preset_label]
        st.caption(f"{w_cm:.0f} × {h_cm:.0f} cm")

    orientation = st.radio("Orientation", ["Portrait", "Landscape"])
    if orientation == "Portrait" and w_cm > h_cm:
        w_cm, h_cm = h_cm, w_cm
        st.caption(f"Effective: {w_cm:.0f} × {h_cm:.0f} cm (swapped)")
    elif orientation == "Landscape" and h_cm > w_cm:
        w_cm, h_cm = h_cm, w_cm
        st.caption(f"Effective: {w_cm:.0f} × {h_cm:.0f} cm (swapped)")

    fit_mode = st.selectbox("Fit method", ["pad", "crop"])

    target_ratio = cm_to_ratio(w_cm, h_cm)
    if provider == "Google":
        provider_ratio = nearest_google_aspect_ratio(target_ratio)
        provider_size = None
    else:
        provider_ratio = None
        if resolution == "1K":
            provider_size = nearest_openai_size_1k(target_ratio)
        else:
            allow = settings.openai_allow_unverified_sizes
            size_str, _ = openai_size_for_tier(target_ratio, resolution, allow)
            if size_str is None and not allow:
                st.warning("2K/4K undocumented for this OpenAI model. Trying 1K.")
                provider_size = nearest_openai_size_1k(target_ratio)
            else:
                provider_size = size_str

    canvas_info = {
        "width_cm": w_cm, "height_cm": h_cm, "orientation": orientation,
        "target_ratio": target_ratio, "provider_ratio": provider_ratio,
        "provider_size": provider_size, "fit_mode": fit_mode,
        "canvas_note": canvas_note(w_cm, h_cm, orientation),
        "palette": "silver", "finish": "flat",
        "transparent": False, "notes": "",
    }

    # 5. Palette (styles with palette=True)
    palette_instruction = ""
    if style_supports_palette(style_key):
        palette_name = st.selectbox("Colour palette", ["silver", "gold"])
        canvas_info["palette"] = palette_name
        if palette_name == "gold":
            finish = st.selectbox(
                "Gold finish", ["flat", "metallic"],
                format_func=lambda f: {
                    "flat": "Flat tone", "metallic": "Metallic foil"
                }.get(f, f),
            )
            canvas_info["finish"] = finish
        palette_instruction = build_palette_instruction(
            palette_name, canvas_info["finish"]
        )
        st.caption(
            "Silver = default gray palette (v2 identical)" if palette_name == "silver"
            else "Gold tones replace gray; black background stays."
        )

    # 6. Style-specific options
    bg_instruction = ""
    painting_style = "painterly digital painting with rich colour and visible brush strokes"
    caricature_level = "medium"
    collage_layout = "Auto"
    collage_gap = "Small"
    collage_background = "White"
    combine_layout = "Group portrait, natural arrangement"

    if style_key == "background":
        bg_mode = st.radio(
            "Background mode",
            ["Remove", "Solid colour", "Scene description"],
        )
        if bg_mode == "Remove":
            if provider == "Google":
                st.warning("Transparent not available with Google. Use a solid colour.")
                bg_instruction = "Replace background with solid white #FFFFFF."
            else:
                bg_instruction = "Remove background entirely. Make it transparent."
                canvas_info["transparent"] = True
        elif bg_mode == "Solid colour":
            bg_colour = st.color_picker("Background colour", "#FFFFFF")
            bg_instruction = f"Replace background with solid colour {bg_colour}."
        elif bg_mode == "Scene description":
            bg_desc = st.text_input(
                "Describe the scene",
                placeholder="A sunny beach with palm trees",
            )
            bg_instruction = (
                f"Replace background with: {bg_desc}" if bg_desc
                else "Replace background with plain white."
            )
    elif style_key == "painting":
        painting_style = st.selectbox("Painting sub-style", [
            "painterly digital painting with rich colour and visible brush strokes",
            "oil painting with thick visible brushwork and rich colour",
            "watercolour painting with soft washes and transparency",
            "acrylic painting with bold colour and smooth blending",
        ])
    elif style_key == "caricature":
        caricature_level = st.selectbox("Intensity", ["light", "medium", "strong"])
    elif style_key == "collage":
        collage_layout = st.selectbox("Layout", [
            "Auto", "2 side by side", "2 stacked", "3 panels",
            "2x2 grid", "3x2 grid", "3x3 grid", "Freeform artistic",
        ])
        collage_gap = st.selectbox("Gap", ["None", "Small", "Large"])
        collage_background = st.selectbox("Background", ["White", "Black"])
    elif style_key == "combine":
        combine_layout = st.selectbox("Layout", [
            "Group portrait, natural arrangement",
            "Group portrait, side by side",
        ])

    # 7. Client instructions (sidebar)
    st.subheader("Client instructions")
    face_notes = st.text_area(
        "Face, skin & style notes",
        placeholder=(
            "e.g. Face is too dark — keep skin tone natural and match the original face exactly. "
            "Face should be brighter. Skin colour must match the photo."
        ),
        help="Write any instructions about face tone, skin colour, or style adjustments here.",
        label_visibility="collapsed",
    )

    # 8. Frame Extension (Canvas Wrap)
    st.subheader("Canvas Frame")
    frame_enabled = st.checkbox("Add canvas wrap border", value=True,
                                 help="2cm gray outer + 3cm black inner border with logo at top.")
    frame_config = {"enabled": False}
    if frame_enabled:
        st.markdown("**2cm gray** outer + **3cm black** inner border")
        st.caption("Logo from assets/logo.png placed at top-centre.")
        # Load logo from assets folder if available
        _logo_bytes = None
        _logo_path = Path(__file__).resolve().parent / "assets" / "logo.png"
        if _logo_path.exists():
            _logo_bytes = _logo_path.read_bytes()
        frame_config = {
            "enabled": True,
            "outer_width_cm": 2.0,
            "inner_width_cm": 3.0,
            "outer_color": [192, 192, 192],
            "inner_color": [0, 0, 0],
            "logo_bytes": _logo_bytes,
        }
        st.caption(
            f"Canvas + 5cm each side = "
            f"{(canvas_info['width_cm'] or 0) + 10:.0f} × "
            f"{(canvas_info['height_cm'] or 0) + 10:.0f} cm"
        )

    # 9. Custom Prompt Management
    st.subheader("Prompt Settings")
    _default_prompt_preview = build_prompt(
        style_key,
        aspect_ratio=canvas_info.get("provider_ratio") or "3:4",
        target_ratio=canvas_info.get("target_ratio", 0.75),
        canvas_note_text=canvas_info.get("canvas_note", ""),
        palette_instruction=palette_instruction,
        subject_notes=face_notes or "None. Preserve the original subjects faithfully.",
        background_instruction=bg_instruction,
        painting_style=painting_style,
        caricature_level=caricature_level,
        collage_layout=collage_layout,
        collage_gap=collage_gap,
        collage_background=collage_background,
        combine_layout=combine_layout,
        n=1,
        index=1,
    )
    _saved_custom = load_custom_prompt(style_key)
    _params_tuple = (
        style_key,
        canvas_info.get("provider_ratio") or "3:4",
        canvas_info.get("canvas_note", ""),
        palette_instruction,
        face_notes,
        bg_instruction,
        painting_style,
        caricature_level,
        collage_layout,
        collage_gap,
        collage_background,
        combine_layout,
    )
    _params_hash = hash(_params_tuple)
    _editor_key = "prompt_editor"

    # Handle pending reset BEFORE widget is created
    if st.session_state.pop("_reset_prompt", False):
        reset_custom_prompt(style_key)
        _saved_custom = None
        st.session_state[_editor_key] = _default_prompt_preview

    if st.session_state.get("_prompt_params_hash") != _params_hash:
        st.session_state["_prompt_params_hash"] = _params_hash
        st.session_state[_editor_key] = _saved_custom or _default_prompt_preview

    if _saved_custom:
        st.markdown("✅ **Custom prompt active**")
    else:
        st.markdown("ℹ️ **Default prompt active**")

    st.text_area(
        "Prompt",
        key=_editor_key,
        height=200,
        label_visibility="collapsed",
    )
    _current_prompt = st.session_state.get(_editor_key, "")

    col_sv, col_rs, col_dl = st.columns(3)
    with col_sv:
        if st.button("💾 Save", use_container_width=True):
            if _current_prompt.strip():
                save_custom_prompt(style_key, _current_prompt.strip())
                st.rerun()
            else:
                st.warning("Prompt cannot be empty.")
    with col_rs:
        if st.button("↩️ Default", use_container_width=True):
            st.session_state["_reset_prompt"] = True
            st.rerun()
    with col_dl:
        _active = _saved_custom or _default_prompt_preview
        st.download_button(
            "📥 .txt",
            data=_active,
            file_name=f"prompt_{style_key}.txt",
            mime="text/plain",
            use_container_width=True,
        )
    st.caption("Edits take effect after clicking Save.")

    _custom_prompt_for_gen = _saved_custom

    n_hint = max(style_info["min_photos"], 1)
    st.caption(cost_preview_text(provider, model, resolution, n_hint, pricing_data))
    st.divider()
    


def _run_generation(settings_, provider_, style_key_, style_info_,
                    photos_, refs_, bg_upload_, canvas_info_, resolution_,
                    palette_instruction_, bg_instruction_,
                    painting_style_, caricature_level_, collage_layout_,
                    collage_gap_, collage_background_, combine_layout_,
                    notes_, merge_mode_, pricing_data_, custom_prompt_=None,
                    frame_config_=None):
    style_opts = {
        "painting_style": painting_style_,
        "caricature_level": caricature_level_,
        "collage_layout": collage_layout_,
        "collage_gap": collage_gap_,
        "collage_background": collage_background_,
        "combine_layout": combine_layout_,
    }
    with st.spinner(f"Processing {len(photos_)} photo(s)…"):
        if merge_mode_:
            results = process_merge(
                settings_, provider_, style_key_, photos_, refs_, style_info_,
                canvas_info_, resolution_, palette_instruction_,
                bg_instruction_, style_opts, custom_prompt=custom_prompt_,
                frame_config=frame_config_,
            )
            st.session_state.latest_results = [results]
            if results["success"]:
                st.success("Done! Save below.")
            else:
                st.error(f"Failed: {results.get('error', '')}")
        else:
            results = process_batch(
                settings_, provider_, style_key_, photos_, refs_, style_info_,
                canvas_info_, resolution_, palette_instruction_,
                bg_instruction_, style_opts, custom_prompt=custom_prompt_,
                frame_config=frame_config_,
            )
            st.session_state.latest_results = results
            sc = sum(1 for r in results if r["success"])
            fc = sum(1 for r in results if not r["success"])
            if sc:
                st.success(f"{sc}/{len(results)} done.")
            # ── Tabs ────────────────────────────────────────────────────────────
create_tab, history_tab = st.tabs(["Create sketch", "Saved history"])


# ══════════════════════════════════════════════════════════════════════
# Helpers (defined before create_tab so buttons can reference them)
# ══════════════════════════════════════════════════════════════════════

def _save_all_results(settings_, results_, photos_):
    saved = 0
    for res in results_:
        if res["success"] and res["image"]:
            try:
                pi = res.get("photo_index", 0)
                pf = photos_[pi] if pi < len(photos_) else photos_[0]
                pb = prepare_image(pf.getvalue() if hasattr(pf, "getvalue") else pf)
                fake = {"image": res["image"], "metadata": res["metadata"]}
                meta = save_result(settings_.data_dir, fake, [pb], res.get("photo_name", "photo"))
                res["metadata"] = meta
                saved += 1
            except (OSError, ValueError) as e:
                st.warning(f"Could not save {res.get('photo_name', '')}: {e}")
    st.success(f"Saved {saved} result(s).")
    st.rerun()


def _retry_failed(settings_, provider_, style_key_, style_info_,
                  photos_, refs_, bg_upload_, canvas_info_, resolution_,
                  palette_instruction_, bg_instruction_,
                  painting_style_, caricature_level_, collage_layout_,
                  collage_gap_, collage_background_, combine_layout_,
                  notes_, merge_mode_, custom_prompt_=None,
                  frame_config_=None):
    existing = st.session_state.get("latest_results", [])
    new_results = []
    for res in existing:
        if res["success"]:
            new_results.append(res)
        else:
            pi = res.get("photo_index", 0)
            if pi < len(photos_) and not merge_mode_:
                single = [photos_[pi]]
                retry = process_batch(
                    settings_, provider_, style_key_, single, refs_, style_info_,
                    canvas_info_, resolution_, palette_instruction_,
                    bg_instruction_, {
                        "painting_style": painting_style_,
                        "caricature_level": caricature_level_,
                        "collage_layout": collage_layout_,
                        "collage_gap": collage_gap_,
                        "collage_background": collage_background_,
                        "combine_layout": combine_layout_,
                    },
                    custom_prompt=custom_prompt_,
                    frame_config=frame_config_,
                )
                new_results.extend(retry)
            else:
                new_results.append(res)
    st.session_state.latest_results = new_results
    st.success("Retry done.")
    st.rerun()


def _offer_zip_download(successful_):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for idx, res in enumerate(successful_):
            name = res.get("photo_name", f"sketch_{idx+1}")
            zf.writestr(f"{name}.png", res["image"])
            zf.writestr(
                f"{name}_metadata.json",
                json.dumps(res["metadata"], indent=2, ensure_ascii=False),
            )
    buf.seek(0)
    st.download_button(
        "📦 Download all as ZIP", buf, "sketches.zip", "application/zip",
        use_container_width=True,
    )

with create_tab:
    col_left, col_right = st.columns([1, 1], gap="large")
    with col_left:
        st.subheader("Photos")
        max_photos = style_info["max_photos"]
        min_photos = style_info["min_photos"]
        label = f"Upload photo{'s' if max_photos > 1 else ''}"
        if merge_mode:
            label += f" ({min_photos}–{max_photos})"
        elif max_photos > 1:
            label += f" (up to {max_photos})"
        uploaded = st.file_uploader(
            label, type=["png", "jpg", "jpeg", "webp"],
            accept_multiple_files=(max_photos > 1), key="photos",
        )
        if isinstance(uploaded, list):
            photos = uploaded
        elif uploaded is None:
            photos = []
        else:
            photos = [uploaded]
        if photos:
            ok, msg = validate_photo_count(style_key, len(photos))
            if not ok:
                st.error(msg)
            else:
                cols = st.columns(min(len(photos), 4))
                for i, ph in enumerate(photos):
                    with cols[i % 4]:
                        st.image(ph, caption=ph.name, width=140)

    with col_right:
        st.subheader("Reference artwork (optional)")
        refs = st.file_uploader(
            "Up to 3 style examples", type=["png", "jpg", "jpeg", "webp"],
            accept_multiple_files=True, key="references",
        ) or []
        if refs:
            st.image(refs[:3], caption=[r.name for r in refs[:3]], width=140)

    bg_upload = None
    if style_key == "background" and st.checkbox("Upload background image", False):
        bg_upload = st.file_uploader(
            "Background image", type=["png", "jpg", "jpeg", "webp"], key="bg_img"
        )

    notes = st.text_area(
        "Additional corrections (optional)",
        placeholder="e.g. simplify hair ribbons and preserve the hand tattoo.",
    )
    # Merge sidebar face_notes with additional corrections
    if face_notes and notes:
        canvas_info["notes"] = face_notes + "\n" + notes
    elif face_notes:
        canvas_info["notes"] = face_notes
    else:
        canvas_info["notes"] = notes

    total_img = len(photos) + len(refs) + (1 if bg_upload else 0)
    if photos:
        if provider == "Google" and total_img > 14:
            st.error(f"Google limit: 14 images (have {total_img})")
        elif provider == "OpenAI" and total_img > 16:
            st.error(f"OpenAI limit: 16 images (have {total_img})")

    can_gen = len(photos) >= style_info["min_photos"] and len(photos) <= style_info["max_photos"]
    btn_label = "Generate sketch"
    if photos and not merge_mode:
        cost_est = None
        try:
            rates = pricing_data.get(provider, {}).get(model, {})
            if provider == "Google":
                tbl = rates.get("image_tokens_by_size", {})
                it = tbl.get(resolution, tbl.get("1K", 1120))
                ir = rates.get("image_output")
                if it and ir:
                    cost_est = it * ir / 1_000_000 * len(photos)
        except Exception:
            pass
        btn_label = f"Generate {len(photos)} sketch(es)"
        if cost_est:
            btn_label += f" · ≈${cost_est:.4f} total"
    elif photos and merge_mode:
        btn_label = f"Generate ({len(photos)} photos, 1 request)"


    if st.button(btn_label, type="primary", use_container_width=True, disabled=not can_gen):
        if time.time() - st.session_state.get("last_attempt", 0) < 5:
            st.warning("Please wait a few seconds before another generation.")
        else:
            st.session_state.last_attempt = time.time()
            if provider == "Google" and total_img > 14:
                st.error(f"Too many images ({total_img}) for Google (max 14).")
            elif provider == "OpenAI" and total_img > 16:
                st.error(f"Too many images ({total_img}) for OpenAI (max 16).")
            else:
                _run_generation(
                    settings, provider, style_key, style_info,
                    photos, refs, bg_upload, canvas_info, resolution,
                    palette_instruction, bg_instruction,
                    painting_style, caricature_level, collage_layout,
                    collage_gap, collage_background, combine_layout,
                    notes, merge_mode, pricing_data,
                    custom_prompt_=_custom_prompt_for_gen,
                    frame_config_=frame_config,
                )

    if "latest_results" in st.session_state:
        results = st.session_state.latest_results
        st.divider()
        st.subheader("Latest results")
        for idx, res in enumerate(results):
            if res["success"] and res["image"]:
                render_result(res["image"], res["metadata"], f"r-{idx}",
                           filename_hint=res.get("photo_name"))
                pc = res["metadata"].get("palette")
                if pc in ("silver", "gold"):
                    w = colour_check_warning(res["image"], pc)
                    if w:
                        st.caption(f"⚠️ {w}")
                cm = res["metadata"].get("canvas", {})
                if cm.get("width_cm"):
                    dims = res["metadata"].get("dimensions", [0, 0])
                    long_px = max(dims)
                    long_cm = max(cm["width_cm"], cm["height_cm"])
                    st.caption(ppi_note(long_px, long_cm))

                # ── Frame adjustment (post-processing, no AI call) ──────
                if res.get("original_image"):
                    with st.expander(f"🎨 Adjust frame — {res.get('photo_name', f'result {idx+1}')}", expanded=True):
                        ow_key = f"ow_{idx}"
                        iw_key = f"iw_{idx}"
                        oc_key = f"oc_{idx}"
                        ic_key = f"ic_{idx}"
                        new_ow = st.slider("Outer width (cm)", 0.5, 5.0,
                                           res["metadata"].get("outer_width_cm", 2.0),
                                           0.5, key=ow_key)
                        new_iw = st.slider("Inner width (cm)", 0.5, 5.0,
                                           res["metadata"].get("inner_width_cm", 3.0),
                                           0.5, key=iw_key)
                        old_oc = res["metadata"].get("outer_color", [192, 192, 192])
                        old_oc_hex = f"#{old_oc[0]:02x}{old_oc[1]:02x}{old_oc[2]:02x}"
                        new_oc_hex = st.color_picker("Outer color", old_oc_hex, key=oc_key)
                        new_oc = [int(new_oc_hex[i:i+2], 16) for i in (1, 3, 5)]
                        old_ic = res["metadata"].get("inner_color", [0, 0, 0])
                        old_ic_hex = f"#{old_ic[0]:02x}{old_ic[1]:02x}{old_ic[2]:02x}"
                        new_ic_hex = st.color_picker("Inner color", old_ic_hex, key=ic_key)
                        new_ic = [int(new_ic_hex[i:i+2], 16) for i in (1, 3, 5)]
                        # Reload logo from assets
                        _adj_logo = None
                        _adj_logo_path = Path(__file__).resolve().parent / "assets" / "logo.png"
                        if _adj_logo_path.exists():
                            _adj_logo = _adj_logo_path.read_bytes()
                        if st.button(f"Update frame #{idx+1}", key=f"upd_frame_{idx}"):
                            cw = cm.get("width_cm", 50)
                            ch = cm.get("height_cm", 70)
                            try:
                                reframed, new_sz = apply_frame_extension(
                                    res["original_image"],
                                    cw, ch,
                                    outer_width_cm=new_ow,
                                    inner_width_cm=new_iw,
                                    outer_color=tuple(new_oc),
                                    inner_color=tuple(new_ic),
                                    logo_bytes=_adj_logo,
                                )
                                res["image"] = reframed
                                res["metadata"]["dimensions"] = list(new_sz)
                                res["metadata"]["outer_width_cm"] = new_ow
                                res["metadata"]["inner_width_cm"] = new_iw
                                res["metadata"]["outer_color"] = new_oc
                                res["metadata"]["inner_color"] = new_ic
                                st.success(f"Frame updated! New size: {new_sz[0]}x{new_sz[1]} px")
                                st.rerun()
                            except (ValueError, OSError) as exc:
                                st.error(f"Frame update failed: {exc}")

                # ── Edit with AI (new API call) ──────────────────────────
                with st.expander(f"✏️ Edit with AI — {res.get('photo_name', f'result {idx+1}')}"):
                    edit_text = st.text_area(
                        "Describe what to change",
                        placeholder="e.g. Make the face brighter, simplify the background, change hair colour to brown...",
                        key=f"edit_txt_{idx}",
                    )
                    # Use the original unframed image for editing
                    edit_source = res.get("original_image", res["image"])
                    if st.button(f"Apply edit #{idx+1}", key=f"apply_edit_{idx}"):
                        if not edit_text.strip():
                            st.warning("Please describe what to change.")
                        else:
                            with st.spinner("Editing with AI — this may take a moment..."):
                                try:
                                    old_prompt = res["metadata"].get("prompt", "")
                                    edit_result = generate_edit(
                                        settings, provider, edit_source, edit_text.strip(),
                                        original_prompt=old_prompt,
                                        provider_ratio=canvas_info.get("provider_ratio") or "3:4",
                                        provider_size=canvas_info.get("provider_size"),
                                        resolution=resolution,
                                    )
                                    # Add the edited result as a new result
                                    edited_meta = edit_result["metadata"]
                                    edited_meta["photo_name"] = f"edited_{res.get('photo_name', 'sketch')}"
                                    edited_meta["style"] = style_key
                                    edited_meta["style_label"] = style_info["label"]
                                    edited_meta["canvas"] = cm if cm else canvas_info
                                    new_entry = {
                                        "image": edit_result["image"],
                                        "metadata": edited_meta,
                                        "success": True,
                                        "error": None,
                                        "photo_index": res.get("photo_index", 0),
                                        "photo_name": edited_meta["photo_name"],
                                    }
                                    results.insert(idx + 1, new_entry)
                                    st.success("Edit complete! New result added below.")
                                    st.rerun()
                                except (GenerationError, ValueError) as exc:
                                    st.error(f"Edit failed: {exc}")

            else:
                st.error(f"❌ {res.get('photo_name', 'Photo')}: {res.get('error', '')}")

        col_remake, col_save = st.columns(2)
        with col_remake:
            if st.button("🔄 Remake all", use_container_width=True):
                if time.time() - st.session_state.get("last_attempt", 0) < 5:
                    st.warning("Please wait a few seconds before another generation.")
                else:
                    st.session_state.last_attempt = time.time()
                    _run_generation(
                        settings, provider, style_key, style_info,
                        photos, refs, bg_upload, canvas_info, resolution,
                        palette_instruction, bg_instruction,
                        painting_style, caricature_level, collage_layout,
                        collage_gap, collage_background, combine_layout,
                        notes, merge_mode, pricing_data,
                        custom_prompt_=_custom_prompt_for_gen,
                        frame_config_=frame_config,
                    )
        with col_save:
            if st.button("💾 Save all successful results to history", type="primary"):
                _save_all_results(settings, results, photos)

        failed = [r for r in results if not r["success"]]
        if failed:
            st.warning(f"{len(failed)} failed. Retry below (new API calls).")
            if st.button("Retry failed only"):
                _retry_failed(
                    settings, provider, style_key, style_info,
                    photos, refs, bg_upload, canvas_info, resolution,
                    palette_instruction, bg_instruction,
                    painting_style, caricature_level, collage_layout,
                    collage_gap, collage_background, combine_layout,
                    notes, merge_mode, custom_prompt_=_custom_prompt_for_gen,
                    frame_config_=frame_config,
                )

        successful = [r for r in results if r["success"] and r["image"]]
        if len(successful) > 1:
            _offer_zip_download(successful)

# ── History tab ─────────────────────────────────────────────────────
with history_tab:
    st.subheader("Saved collection")
    try:
        records = list_records(settings.data_dir)
    except OSError:
        records = []
        st.error("Cannot read history folder. Check permissions.")
    if not records:
        st.info("No saved sketches yet. Generate one above!")
    else:
        known_cost = sum((r.get("cost") or {}).get("estimated_usd") or 0 for r in records)
        unpriced = sum((r.get("cost") or {}).get("estimated_usd") is None for r in records)
        a, b = st.columns(2)
        a.metric("Saved results", len(records))
        b.metric("Estimated cost (priced)", f"${known_cost:.6f}")
        st.caption(f"{unpriced} result(s) with incomplete pricing.")
        cf1, cf2, cf3, cf4 = st.columns(4)
        with cf1:
            fp = st.selectbox("Provider", ["All", "Google", "OpenAI"], key="hp")
        with cf2:
            fs = st.selectbox(
                "Style", ["All"] + list_style_keys(), key="hs",
                format_func=lambda k: "All" if k == "All" else STYLES.get(k, {}).get("label", k),
            )
        with cf3:
            q = st.text_input("Search", key="hq").strip().lower()
        with cf4:
            o = st.selectbox("Order", ["Newest first", "Oldest first"], key="ho")
        d1, d2 = st.columns(2)
        vd = []
        for r in records:
            try:
                vd.append(date.fromisoformat(r["created_at"][:10]))
            except (KeyError, TypeError, ValueError):
                pass
        lo, hi = (min(vd), max(vd)) if vd else (date.today(), date.today())
        with d1:
            after = st.date_input("From", value=lo)
        with d2:
            before = st.date_input("To", value=hi)
        filtered = [
            r for r in records
            if (fp == "All" or r.get("provider") == fp)
            and (fs == "All" or r.get("style") == fs)
            and (not q or q in (
                r.get("original_name", "") + " " + r.get("model", "") + " "
                + (r.get("style") or "") + " " + (r.get("photo_name") or "")
            ).lower())
            and after.isoformat() <= r.get("created_at", "")[:10] <= before.isoformat()
        ]
        if o == "Oldest first":
            filtered.reverse()
        if not filtered:
            st.info("No matches.")
        else:
            st.caption(f"{len(filtered)} match(es).")
            by_key = {r["record_key"]: r for r in filtered}
            k = st.selectbox("Choose a result", list(by_key), format_func=lambda kk: (
                f"{by_key[kk].get('created_at', '')[:19].replace('T', ' ')} · "
                f"{by_key[kk].get('original_name', '')} · "
                f"{by_key[kk].get('style', 'portrait')} · "
                f"{by_key[kk].get('provider', '')} · {kk[-6:]}"
            ))
            meta = by_key[k]
            try:
                img = read_file(settings.data_dir, k, "output.png")
                render_result(img, meta, "h-" + k)
                with st.expander("Originals & references"):
                    st.image(read_file(settings.data_dir, k, "original.png"), width=300)
                    for fn in (meta.get("files") or {}).get("references", []):
                        st.image(read_file(settings.data_dir, k, fn), width=200)
                bid = meta.get("batch_id")
                if bid:
                    br = [r for r in records if r.get("batch_id") == bid]
                    if st.checkbox(f"Delete whole batch ({len(br)} results)", key="db" + k):
                        if st.button("Delete batch", key="bdb" + k):
                            delete_batch(settings.data_dir, bid)
                            st.session_state.pop("latest_results", None)
                            st.success(f"Deleted {len(br)} records.")
                            st.rerun()
                ck = "c" + k
                if st.checkbox("Permanently delete this result", key=ck):
                    if st.button("Delete", key="d" + k):
                        delete_record(settings.data_dir, k)
                        st.session_state.pop("latest_result", None)
                        st.rerun()
            except (OSError, ValueError):
                st.error("Cannot open this record.")


