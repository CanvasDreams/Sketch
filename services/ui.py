"""
UI helpers for Sketch Studio v3.
Renders results with v3 metadata (style, palette, canvas, resolution).
"""

import json
import streamlit as st


def render_result(image, metadata, key, filename_hint=None):
    left, right = st.columns([2, 1], gap="large")
    with left:
        st.image(image, use_container_width=True)
    with right:
        st.metric("Output dimensions", " × ".join(map(str, metadata.get("dimensions", []))))
        st.metric("Generation time", f"{metadata.get('seconds', 0)} s")

        # Style info
        style_label = metadata.get("style_label") or metadata.get("style", "")
        if style_label:
            st.caption(f"Style: {style_label}")
        palette = metadata.get("palette")
        if palette:
            finish = metadata.get("finish", "flat")
            st.caption(f"Palette: {palette} ({finish})")

        # Canvas info
        canvas = metadata.get("canvas") or {}
        if canvas.get("width_cm"):
            st.caption(
                f"Canvas: {canvas['width_cm']:.0f} × {canvas['height_cm']:.0f} cm "
                f"({canvas.get('orientation', '')}), fit: {canvas.get('fit', 'pad')}"
            )

        # Resolution
        tier = metadata.get("resolution_tier")
        if tier:
            st.caption(f"Resolution: {tier}")

        cost = metadata.get("cost") or {}
        estimate = cost.get("estimated_usd")
        subtotal = cost.get("known_subtotal_usd")
        st.metric("Estimated cost (USD)", f"${estimate:.6f}" if estimate is not None else "Unavailable")
        if estimate is None and subtotal is not None:
            st.caption(f"Known components only: ${subtotal:.6f}; not the full request cost.")
        st.caption("Estimate, not an invoice. Check provider billing for the actual charge.")
        st.caption(f"{metadata.get('provider', '')} / {metadata.get('model', '')}")
        st.caption(metadata.get("created_at", ""))
        _dl_name = filename_hint or "sketch"
        # Always use .png extension (output is always PNG)
        import os as _os
        _base, _ext = _os.path.splitext(_dl_name)
        if _ext.lower() in (".jpg", ".jpeg", ".webp", ".png"):
            _dl_name = _base + ".png"
        elif not _ext:
            _dl_name += ".png"
        st.download_button(
            "Download sketch PNG", image, _dl_name, "image/png",
            key=f"png-{key}", use_container_width=True,
        )
        st.download_button(
            "Download metadata JSON", json.dumps(metadata, indent=2, ensure_ascii=False),
            "generation.json", "application/json", key=f"json-{key}", use_container_width=True,
        )
        with st.expander("Cost breakdown"):
            for label, value in cost.get("breakdown_usd", {}).items():
                st.write(f"{label.replace('_', ' ').capitalize()}: ${value:.8f}")
            for note in cost.get("notes", []):
                st.caption(note)
            if not cost.get("breakdown_usd"):
                st.caption("No complete pricing data available for this model/request.")