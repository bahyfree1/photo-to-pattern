# Photo to Pattern

Draft a real-scale sewing pattern from a garment photo, or from measurements you type.

Free and open source. No account, no paid API needed: the drafting itself runs on your machine. It gives you pattern pieces as SVG, a tiled PDF you print at 100% and tape together, plain DXF, and an AAMA/ASTM DXF for pattern software such as Gerber AccuMark.

[العربية](README.ar.md)

![The app](screenshots/01-app.png)

**Beta.** The drafts are simple and approximate, and the fit is a rule of thumb. Sew a test garment in cheap fabric before you cut your real one.

## Quick start

```bash
pip install -r requirements.txt && streamlit run streamlit_app.py
```

Open <http://localhost:8501>. On Debian/Ubuntu the Cairo library is also needed (`sudo apt install libcairo2 libffi-dev`); that is what `packages.txt` installs on Streamlit Community Cloud.

There is a second, plainer interface if you prefer Gradio:

```bash
pip install gradio pandas && python app.py
```

Tested on Linux with Python 3.10-3.12. On Windows, `cairosvg` needs the Cairo DLLs, so Linux or WSL is the easy path.

## What you get

Pick a garment, a size or your own measurements, then press **Make pattern**:

- `preview` image of every piece, with grain lines and piece names
- **SVG** of the whole layout, real scale in cm
- **PDF** tiled onto A4, Letter or A3 with crop marks, a 10 x 10 cm check square and "row 1 col 1" style labels, so you can verify the print size
- **DXF** (R12) that opens in most CAD and pattern programs
- **AAMA/ASTM DXF**: one block per piece in millimetres, numbered layers (1 = cut line, 4 = notches, 14 = sew line), grain lines and text, multi-size in one file
- a short `guide.txt` with the options used

![Result](screenshots/02-result.png)

![A printed tile](screenshots/03-print-page.png)

Seam allowance defaults to 1 cm (dashed red line = cutting line, solid black = sewing line). Hem allowance, neck facings and a plain lining option are separate switches. Sizes are typical body measurements you can edit; grading is a fresh draft per size, not point-by-point grading rules.

## How a photo becomes a pattern

Worth being clear about, because "photo to pattern" sounds like more than it is:

1. The photo is sent to a vision model (free Cloudflare Workers AI, with Google Gemini as a backup) with a fixed question: which garment family is this, how long, sleeve length, neckline type and depth, how loose. It answers with a small JSON guess.
2. That guess only fills in the dropdowns. The pattern itself is **drafted parametrically**: your measurements plus the style options go into [GarmentCode](https://github.com/maria-korosteleva/GarmentCode) programs, which produce the piece outlines.
3. Nothing is measured off the photo. There is no 3D reconstruction, no silhouette tracing, no dart or pocket detection.

So a photo can save you a minute of choosing options. It cannot copy a design. Expect the family, sleeve length and general looseness to be right most of the time, and the neckline and exact proportions to need correcting by hand. Always check every field against the photo before drafting.

Without any key the tool works completely, by hand: choose the garment type and options yourself and the photo is just a reference image.

To switch photo reading on, copy `.env.example` to `.env` (or use Streamlit secrets) and fill in either:

- `CF_ACCOUNT_ID` + `CF_API_TOKEN` for Cloudflare Workers AI (free tier, no card), or
- `GEMINI_API_KEY` for Google AI Studio.

## Honest limits

- **Simple garment families only.** No pockets, cuffs, pleats, vents or lapels. Lining and neck facings are plain copies or strips of the main pieces, not tailored.
- **Reliability is labelled per garment in the app.** Tops, trousers, shorts, skirts and simple dresses are marked Solid; jacket, jumpsuit, kaftan, coat and the unusual skirt shapes are marked Approximate.
- **Fit from a photo is a guess.** It reads looseness, not how the garment actually hangs.
- **Sizes are typical values, not a standard.** They come from common size charts and are editable.
- **The AAMA/ASTM DXF is structure-checked, not Gerber-tested.** The exporter checks block count, closed outlines, layers and units. It has not been round-tripped through Gerber AccuMark. If you import it there: ASTM/AAMA DXF, metric (mm), scale 1:1, choose a storage area first.
- **Not done yet:** kids sizes, wrap dress, editing a single piece by hand, true multi-size nesting.
- **Beta.** Tester feedback so far has been about collars, seam and hem allowance, facings, lining and label overlap. Expect more.

If you need a pattern you can trust for production, take these drafts to a pattern maker, or use established pattern software.

## Feedback form (optional)

The app has a feedback box for testers: text, file attachments or a voice note. With `FEEDBACK_REPO` and `FEEDBACK_TOKEN` set (a fine-grained token that can write to a private repo), each note is committed there privately; without them the form is disabled and says so.

## Licence

MIT for this project, see [LICENSE](LICENSE).

The pattern geometry is [GarmentCode](https://github.com/maria-korosteleva/GarmentCode) by Maria Korosteleva (MIT, ETH Zurich), shipped unchanged in `vendor_GarmentCode.b64.txt` (base64 of a tar.xz, unpacked at startup); its licence is in [LICENSE-GarmentCode.txt](LICENSE-GarmentCode.txt).

FreeSewing (MIT) and Seamly2D (GPL-3+) were studied for approach only; no code from them is included. Ideas about ease values and workflow came from public documentation.

## Contributing

Issues with a photo, the options you chose and a picture of the printed result are the most useful thing you can send. Draft quality is where this needs work.
