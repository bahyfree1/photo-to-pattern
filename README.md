# Photo to Pattern (beta)
Free web tool: choose a garment (or let a photo suggest it), set style and measurements, get a real-scale sewing pattern as SVG, A4-tiled PDF, DXF and an AAMA-style DXF, for several sizes at once, with optional seam allowance.

Pattern geometry: [GarmentCode](https://github.com/maria-korosteleva/GarmentCode) (MIT, ETH Zurich), shipped unchanged in `vendor_GarmentCode.b64.txt` (base64 of a tar.xz, unpacked at startup; its MIT license is inside).

Limits: draft quality, simple garment families, no pockets/cuffs/pleats/vents, jacket is approximate, AAMA-style DXF untested with Gerber AccuMark. Make a test garment first.

Web app (Streamlit): `pip install -r requirements.txt && streamlit run streamlit_app.py`
Alternative Gradio UI: `pip install gradio pandas && python app.py`
Optional photo auto-reading: set env var `GEMINI_API_KEY` (free key from Google AI Studio) as a secret (`GEMINI_API_KEY`); without it the tool works with manual options.

## Features
19 garment types (including a circle cape with optional hood) (tops, trousers, skirts, 6 dresses, jumpsuit, kaftan/abaya, coat), each labelled Solid or Approximate. Style variants (necklines, sleeves, skirt shapes, fit), set a length in cm per size, notches and piece names, women EU 32-54 and men XS-3XL size charts, tiled A4/Letter/A3 PDF. DXF output is checked with ezdxf (no audit errors, closed outlines, real cm scale); the AAMA-style DXF has not been tested in Gerber AccuMark. Not done: kids sizes, wrap dress, piece editing.

## Added after tester feedback (Nov 29)
Seam allowance default is now 1 cm (dashed red line = cutting line, black = sewing line). Separate hem allowance on the bottom edge (default 3 cm). Optional neck facing pieces and optional lining pieces (plain copies of the main pieces, shorten the lining 2 cm at the hem). Back neckline depth slider (default shallow); jacket and coat default to a shallower front neckline. Not drafted: hem details such as vents, bands or pockets from a photo, tailored lining.

## Feedback
The app has a private feedback form. Submissions go to a private repository, not shown to other testers.

## Licences and credits
- GarmentCode (MIT, ETH Zurich): see LICENSE-GarmentCode.txt.
- Fit selector (Fitted/Regular/Loose/Coat) sets ease in cm at the bust (our own rule-of-thumb values, editable); optional extra measurements (sleeve, back waist length, hip depth, neck) scale the draft against typical ratios.
- Ideas about ease and workflow were studied from public docs only. No proprietary code or assets are used. FreeSewing (MIT) and Seamly2D (GPL-3+, no code copied) were reviewed for approach only.
