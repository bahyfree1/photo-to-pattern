---
title: Photo to Pattern
emoji: 🧵
colorFrom: pink
colorTo: purple
sdk: gradio
sdk_version: 6.32.0
app_file: app.py
pinned: false
license: mit
---
# Photo to Pattern (prototype)
Free web tool: choose a garment (or let a photo suggest it), set style and measurements, get a real-scale sewing pattern as SVG, A4-tiled PDF, DXF and an AAMA-style DXF, for several sizes at once, with optional seam allowance.

Pattern geometry: [GarmentCode](https://github.com/maria-korosteleva/GarmentCode) (MIT, ETH Zurich), shipped unchanged in `vendor_GarmentCode.b64.txt` (base64 of a tar.xz, unpacked at startup; its MIT license is inside).

Limits: draft quality, simple garment families, no pockets/cuffs/pleats/lining, jacket is approximate, AAMA-style DXF untested with Gerber AccuMark. Make a test garment first.

Run locally: `pip install -r requirements.txt gradio && python app.py`
Optional photo auto-reading: set env var `GEMINI_API_KEY` (free key from Google AI Studio) as a Space secret; without it the tool works with manual options.
