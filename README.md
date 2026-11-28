# Photo to Pattern (prototype)
Free web tool: choose a garment (or let a photo suggest it), set style and measurements, get a real-scale sewing pattern as SVG, A4-tiled PDF, DXF and an AAMA-style DXF, for several sizes at once, with optional seam allowance.

Pattern geometry: [GarmentCode](https://github.com/maria-korosteleva/GarmentCode) (MIT, ETH Zurich), shipped unchanged in `vendor_GarmentCode.b64.txt` (base64 of a tar.xz, unpacked at startup; its MIT license is inside).

Limits: draft quality, simple garment families, no pockets/cuffs/pleats/lining, jacket is approximate, AAMA-style DXF untested with Gerber AccuMark. Make a test garment first.

Web app (Streamlit): `pip install -r requirements.txt && streamlit run streamlit_app.py`
Alternative Gradio UI: `pip install gradio pandas && python app.py`
Optional photo auto-reading: set env var `GEMINI_API_KEY` (free key from Google AI Studio) as a secret (`GEMINI_API_KEY`); without it the tool works with manual options.
