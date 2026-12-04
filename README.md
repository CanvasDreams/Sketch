# Sketch Studio v3 — Client guide

A single-user Streamlit application for AI-powered portrait transformation with 9 art styles, canvas sizing, and resolution control. Supports Google Gemini and OpenAI GPT Image providers.

## Start quickly
1. Clone the repo and open the project folder.
2. Copy `.env.example` to `.env` and enter your API keys.
3. Run `uv sync` to install dependencies (Python 3.13 required).

Do not copy an old running `.venv` into a different directory; reuse it in place or create a fresh one. Keep existing history and keys backed up before updating.

## Basic workflow
1. **Select an art style** in the sidebar — 9 styles available (see below).
2. **Choose the model/provider** (Google Gemini or OpenAI).
3. **Pick output resolution** — 1K (default), 2K, or 4K (model-dependent support).
4. **Set canvas dimensions** — presets (50×70, 60×80, 70×100 cm) or custom width/height, plus Portrait/Landscape orientation and crop/pad fit.
5. **Choose palette** — Silver or Gold (available for Portrait and Mono Flat Portrait styles).
6. **Upload photos** — number depends on the style (1 for single-photo styles, up to 10 for batch styles, up to 9 for collage).
7. **Configure style-specific options** (background mode, painting sub-style, caricature intensity, collage/combine layout).
8. Click **Generate** — the button shows estimated cost before clicking.

## Art styles (9)

| # | Style | Mode | Min photos | Max photos | Palette |
|---|-------|------|-----------|-----------|---------|
| 1 | Portrait | per-photo | 1 | 1 | Silver/Gold |
| 2 | Mono Flat Portrait | per-photo | 1 | 1 | Silver/Gold |
| 3 | Photo Retouch | per-photo | 1 | 1 | — |
| 4 | Background Remove/Change | per-photo | 1 | 1 | — |
| 5 | Digital Pencil Drawing | per-photo | 1 | 1 | — |
| 6 | Digital Painting | per-photo | 1 | 1 | — |
| 7 | Caricature | per-photo | 1 | 1 | — |
| 8 | Combine Pictures | merge | 2 | 10 | — |
| 9 | Photo Collage | merge | 2 | 9 | — |

- **Per-photo** styles process each photo as a separate API request and display individual results.
- **Merge** styles (Combine, Collage) send all photos in one request and display a single result.

### Canvas dimensions
- Presets: 50×70 cm, 60×80 cm, 70×100 cm
- Custom: any width/height in cm (minimum 10 cm each)
- Orientation toggle: Portrait (tall) or Landscape (wide)
- Fit method: **Pad** (adds background) or **Crop** (trims to fit the target ratio)
- The app maps your cm ratio to the nearest supported provider aspect ratio

### Output resolution
- **1K** (~1024 px): supported by all models, default
- **2K** (~2048 px): supported by current Google and OpenAI models
- **4K** (~4096 px): supported by Google models, best-effort on current OpenAI models
- Unverified size combinations warn the user before proceeding

### Silver/Gold palette
- **Silver**: grayscale/monochrome output (empty instruction — prompt-driven grayscale)
- **Gold**: warm gold-tone override with optional Metallic Foil finish
- Only available for styles 1 (Portrait) and 2 (Mono Flat Portrait)
- After generation, a local colour check warns if the result doesn't match the chosen palette

### Style-specific options
- **Background Remove**: upload a background image or use "no background" for transparent output
- **Digital Painting**: choose Oil, Watercolor, or Acrylic sub-style
- **Caricature**: set intensity to Light, Medium, or Strong
- **Collage**: arrange layout (Grid/Freeform/Row), gap, and background color
- **Combine**: layout description and optional background instruction

### Reference photos
- Upload up to 3 reference images to guide the AI style
- The reference is used as additional visual context in the prompt

## Saved history and deletion
Every successful generation automatically saves a self-contained record:

```
app_data/
  YYYY-MM-DD/
    unique_record_id/
      output.png
      original_01.png         # one per uploaded photo
      reference_01.png        # only if supplied
      background.png          # only for Background Change style
      metadata.json
```

The date is UTC. The JSON now contains **v3 metadata**: `schema_version`, `style`, `palette`, `finish`, `canvas` (width_cm, height_cm, orientation, fit), `resolution_tier`, `batch_id`, and `photo_index`/`photo_name` for batch items.

Use **Saved history** to:
- Filter by style, provider, and date range.
- Search by original filename or model ID.
- View, redownload, and manage records.
- **Delete a batch** to remove all records with the same batch_id.

There is no recycle bin or undelete. Back up `app_data` securely.

## Understanding the dollar amount
The UI shows **Estimated cost (USD)**, not exact billed cost. The image APIs return token usage, not a final invoice. `services/pricing.py` uses that usage and the editable standard USD rates in `pricing.json`. Current default-model rates were checked on 2026-12-04 using:
- https://developers.openai.com/api/docs/models/gpt-image-2.6-sunburst
- https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-image

The estimate includes input and image/text/thinking output when usage details are available. Size-aware pricing uses `image_tokens_by_size` in pricing.json (1K/2K/4K entries). Only the exact configured model IDs with entries in pricing.json are priced.

## Settings
`.env` configures:

```
OPENAI_API_KEY=
GOOGLE_API_KEY=
OPENAI_IMAGE_MODEL=gpt-image-2.6-sunburst
GOOGLE_IMAGE_MODEL=gemini-3.1-flash-image
OPENAI_QUALITY=low
GOOGLE_IMAGE_SIZE=1K
DEFAULT_OUTPUT_RESOLUTION=1K
MAX_BATCH_PHOTOS=10
MAX_MERGE_PHOTOS=10
MAX_COLLAGE_PHOTOS=9
OPENAI_ALLOW_UNVERIFIED_SIZES=false
APP_DATA_DIR=app_data
APP_PASSWORD=
REQUIRE_PASSWORD=false
```

**New v3 settings:**
- `DEFAULT_OUTPUT_RESOLUTION`: one of `1K`, `2K`, `4K`
- `MAX_BATCH_PHOTOS`: max uploads for per-photo styles (default 10)
- `MAX_MERGE_PHOTOS`: max uploads for Combine style (default 10)
- `MAX_COLLAGE_PHOTOS`: max uploads for Collage style (default 9)
- `OPENAI_ALLOW_UNVERIFIED_SIZES`: set `true` to allow untested OpenAI resolution tiers

## Privacy, access and cloud deployment
- Photos are sent to the selected external AI provider. Use images you are permitted to process and review that provider's terms/retention policy.
- Do not commit `.env` or `app_data`. Their paths are excluded by `.gitignore`.
- Local launchers bind to 127.0.0.1. No password is required by default for local use.
- Before cloud exposure set a strong APP_PASSWORD and REQUIRE_PASSWORD=true.
- Configure provider budget controls and host/network access restrictions.
- `render.yaml` is a deployment starting point; it does NOT provision persistent storage automatically.

## Developer structure
```
app.py                     Streamlit layout and workflow (v3)
config.py                  environment configuration with new v3 settings
models/                    separate provider HTTP adapters
services/auth.py           optional password access
services/batch.py           per-photo batch and merge processing
services/canvas.py          cm→ratio conversion, provider mapping, pad/crop
services/generation.py      provider orchestration with v3 metadata
services/images.py          validation, image normalization, alpha handling
services/palettes.py        Silver/Gold palette instructions and colour checks
services/pricing.py         transparent USD estimates with size-aware rates
services/prompts.py         dynamic prompt builder from per-style templates
services/resolution.py      1K/2K/4K tier support and validation
services/storage.py         atomic folder save, listing, reads and deletion
services/styles.py          style registry (9 styles, modes, limits)
services/ui.py              reusable result display with v3 metadata
prompts/*.txt               9 editable style prompt templates
pricing.json                editable per-model pricing with image_tokens_by_size
app_data/                   persistent local records (starts empty)
tests/                      mocked/offline unit tests (64 tests)
```

## Testing and limitations
Run inside your activated environment:

```
python -m unittest discover -s tests -v
```

64 offline unit tests cover all v3 services: style registry, canvas mapping, resolution tiers, palette instructions, batch/merge processing, pricing, storage, and provider adapters — all with mocked HTTP. No live API calls made during tests.

See TEST_REPORT.txt for actual offline checks.

## Troubleshooting
- **Wrong style output**: adjust the relevant `prompts/<style>.txt` file and restart.
- **Canvas not matching**: the app maps your cm ratio to the nearest supported provider aspect ratio. The sidebar shows which ratio was selected.
- **401**: replace the relevant API key and restart.
- **403/404**: check model availability, region, verification, billing and configured model ID.
- **429**: check quota/billing and rate limits; no automatic retry.
- **Resolution not supported**: the app warns if the model doesn't support your chosen tier.
- **Palette warning**: a local check runs after generation; try regenerating if the result doesn't match.