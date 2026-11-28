import os, json, base64, tempfile, urllib.request
import gradio as gr
import engine

def _num(v, d): 
    try: return float(v)
    except Exception: return d

GARMENTS = list(engine.PRESETS)
NECKS = ["CircleNeckHalf", "VNeckHalf", "SquareNeckHalf", "CurvyNeckHalf", "TrapezoidNeckHalf"]

def default_sizes(body):
    return [[k, *v] for k, v in engine.SIZES[body].items()]

def on_body(body):
    return default_sizes(body)

def read_photo(img_path):
    key = os.environ.get("GEMINI_API_KEY")
    if not key: return gr.update(), "Auto-reading is switched off on this server (no key set). Choose the options by hand, it takes a minute."
    if not img_path: return gr.update(), "Upload a photo first."
    prompt = ('Look at the main garment in the photo. Return ONLY JSON: {"garment": one of ' + json.dumps(GARMENTS) +
      ', "shirt_length": 0.5-3.5 (1.9 = hip length), "fit": 1.0-1.3 (1.0 fitted, 1.3 loose), "sleeve": 0-1.2 (0 sleeveless, 0.3 short, 1.0 wrist), "neck": one of ' + json.dumps(NECKS) +
      ', "neck_depth": 0.3-2, "trouser_width": 0.9-1.3, "trouser_length": 0.3-1.1, "skirt_length": 0.1-0.8}')
    img = base64.b64encode(open(img_path, "rb").read()).decode()
    body = {"contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": "image/jpeg", "data": img}}]}], "generationConfig": {"response_mime_type": "application/json"}}
    try:
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={key}", json.dumps(body).encode(), {"Content-Type": "application/json"})
        d = json.loads(json.load(urllib.request.urlopen(req, timeout=60))["candidates"][0]["content"]["parts"][0]["text"])
    except Exception as e:
        return gr.update(), f"Auto-reading failed ({type(e).__name__}). Choose the options by hand."
    return d, "Photo read. Options below were filled in: check them against the photo, then press Make pattern."

def apply_read(d):
    if not isinstance(d, dict): return [gr.update()] * 8
    g = d.get("garment") if d.get("garment") in GARMENTS else gr.update()
    return [g, d.get("shirt_length", gr.update()), d.get("fit", gr.update()), d.get("sleeve", gr.update()),
            d.get("neck", gr.update()), d.get("neck_depth", gr.update()), d.get("trouser_width", gr.update()), d.get("skirt_length", gr.update())]

def run(garment, body, length, fit, sleeve, neck, neck_depth, pw, plen, skl, sizes_df, picked, seam):
    opts = {}
    if garment in engine.UPPER:
        opts.update({"shirt.length": float(length), "shirt.width": float(fit), "collar.f_collar": neck, "collar.fc_depth": float(neck_depth)})
        if sleeve <= 0.05: opts["sleeve.sleeveless"] = True
        else: opts.update({"sleeve.sleeveless": False, "sleeve.length": float(sleeve)})
    elif garment in ("Trousers", "Shorts"):
        opts.update({"pants.width": float(pw), "pants.length": float(plen) * (0.45 if garment == "Shorts" else 1.0)})
    else:
        opts.update({"skirt.length": float(skl)} if garment == "Skirt (flared)" else {"pencil-skirt.length": float(skl)})
    rows = sizes_df.values.tolist() if hasattr(sizes_df, "values") else sizes_df
    table = {str(r[0]): dict(height=_num(r[1], 168), bust=_num(r[2], 90), waist=_num(r[3], 72), hips=_num(r[4], 96)) for r in rows if str(r[0]).strip()}
    picked = [p for p in picked if p in table] or list(table)[:1]
    sizes = {p: table[p] for p in picked}
    out = tempfile.mkdtemp()
    try:
        prev, z, info = engine.build(garment, opts, body, sizes, float(seam), out)
    except Exception as e:
        raise gr.Error(f"Could not build this combination: {e}")
    return prev, z, info

def make_ui():
    with gr.Blocks(title="Photo to Pattern") as demo:
        gr.Markdown("# Photo to Pattern (prototype)\nPick a garment, set the style and measurements, get a printable sewing pattern. Upload a photo as a reference (auto-reading only works if the server has a key). **Draft quality: always test on cheap fabric first.** Pattern engine: GarmentCode (MIT, ETH Zurich).")
        read_state = gr.State()
        with gr.Row():
            with gr.Column():
                photo = gr.Image(type="filepath", label="Photo of the garment (reference)", height=320)
                with gr.Row():
                    read_btn = gr.Button("Read photo automatically (if available)")
                read_msg = gr.Markdown()
                garment = gr.Dropdown(GARMENTS, value="Blouse (fitted)", label="Garment type")
                body = gr.Radio(["female", "male"], value="female", label="Body model")
                length = gr.Slider(0.8, 3.0, 1.9, step=0.05, label="Top length (1.2 waist, 1.9 hip, 2.5 tunic)")
                fit = gr.Slider(1.0, 1.3, 1.05, step=0.01, label="Looseness (1.0 fitted, 1.3 loose)")
                sleeve = gr.Slider(0, 1.2, 0.3, step=0.05, label="Sleeve length (0 sleeveless, 0.3 short, 1.0 long)")
                neck = gr.Dropdown(NECKS, value="VNeckHalf", label="Neckline")
                neck_depth = gr.Slider(0.3, 2.0, 0.9, step=0.05, label="Neckline depth")
                pw = gr.Slider(0.9, 1.3, 1.0, step=0.05, label="Trouser width")
                plen = gr.Slider(0.3, 1.1, 1.0, step=0.05, label="Trouser/shorts length (1.0 = standard full / standard shorts)")
                skl = gr.Slider(0.1, 0.8, 0.35, step=0.05, label="Skirt length")
            with gr.Column():
                sizes = gr.Dataframe(value=default_sizes("female"), headers=["size", "height cm", "bust/chest cm", "waist cm", "hips cm"], interactive=True, label="Sizes (edit the numbers or add your own measurements)", datatype=["str", "number", "number", "number", "number"], row_count=(1, "dynamic"), column_count=(5, "fixed"))
                picked = gr.CheckboxGroup(list(engine.SIZES["female"]), value=["M"], label="Sizes to generate")
                seam = gr.Slider(0, 3, 1.5, step=0.5, label="Seam allowance (cm, 0 = none)")
                go = gr.Button("Make pattern", variant="primary")
                preview = gr.Image(label="Preview of first size (real scale in the files)")
                files = gr.File(label="Download zip: SVG + A4 PDF (tiled, print at 100%) + DXF + AAMA-style DXF per size")
                info = gr.Textbox(label="Result", lines=3)
        def body_changed(b):
            return default_sizes(b), gr.update(choices=list(engine.SIZES[b]), value=[list(engine.SIZES[b])[1]])
        body.change(body_changed, body, [sizes, picked])
        read_btn.click(read_photo, photo, [read_state, read_msg]).then(apply_read, read_state, [garment, length, fit, sleeve, neck, neck_depth, pw, skl])
        go.click(run, [garment, body, length, fit, sleeve, neck, neck_depth, pw, plen, skl, sizes, picked, seam], [preview, files, info])
        gr.Markdown("**Limits:** simple garment families only (no pockets, collars with stands, cuffs, pleats, linings). Jacket is an approximation. Sizes are typical values you can edit, not a standard. DXF files open in most CAD/pattern software; the AAMA-style DXF is written to the AAMA layer convention but is untested with Gerber AccuMark.")
    return demo

if __name__ == "__main__":
    make_ui().launch()
