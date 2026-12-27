import os, json, base64, tempfile, urllib.request
import streamlit as st
import engine

st.set_page_config(page_title="Photo to Pattern", page_icon="🧵", layout="wide")
GARMENTS = list(engine.PRESETS)
NECKS = ["CircleNeckHalf", "VNeckHalf", "SquareNeckHalf", "CurvyNeckHalf", "TrapezoidNeckHalf", "CircleArcNeckHalf", "Bezier2NeckHalf"]
NECK_STATUS = {"CircleNeckHalf": "Solid", "VNeckHalf": "Solid", "SquareNeckHalf": "Solid", "CurvyNeckHalf": "Solid",
               "TrapezoidNeckHalf": "Approximate", "CircleArcNeckHalf": "Approximate", "Bezier2NeckHalf": "Approximate"}
SKIRT_SHAPES = {"As chosen above": None, "Straight (pencil)": ("PencilSkirt", "pencil-skirt.length", "Solid"), "A-line": ("Skirt2", "skirt.length", "Solid"),
                "Circle": ("SkirtCircle", "flare-skirt.length", "Solid"), "Gored (many panels)": ("SkirtManyPanels", "flare-skirt.length", "Solid"),
                "Asymmetric circle": ("AsymmSkirtCircle", "flare-skirt.length", "Approximate"), "Tiered": ("SkirtLevels", "levels-skirt.length", "Approximate"),
                "Godet": ("GodetSkirt", "skirt.length", "Approximate")}

def _prompt():
    return ('Look at the main garment in the photo. Return ONLY JSON: {"garment": one of ' + json.dumps(GARMENTS) +
      ', "shirt_length": 0.8-3.0 (1.9 = hip length), "fit": one of ["Fitted","Regular","Loose","Coat"], "sleeve": 0-1.2 (0 sleeveless, 0.3 short, 1.0 wrist), "neck": one of ' + json.dumps(NECKS) +
      ', "neck_depth": 0.3-2, "trouser_width": 0.9-1.3, "skirt_length": 0.1-0.8}')

def _secret(name):
    try: return os.environ.get(name) or st.secrets.get(name)
    except Exception: return os.environ.get(name)

def _small_jpeg(data):
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("RGB"); im.thumbnail((640, 640)); b = io.BytesIO(); im.save(b, "JPEG", quality=80); return b.getvalue()

def _json_from(text):
    import re
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else None

def _read_cloudflare(jpg):
    acct, tok = _secret("CF_ACCOUNT_ID"), _secret("CF_API_TOKEN")
    if not (acct and tok): return None
    d = "data:image/jpeg;base64," + base64.b64encode(jpg).decode()
    body = {"messages": [{"role": "user", "content": [{"type": "text", "text": _prompt()}, {"type": "image_url", "image_url": {"url": d}}]}], "max_tokens": 250}
    req = urllib.request.Request(f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/meta/llama-3.2-11b-vision-instruct", json.dumps(body).encode(), {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    return _json_from(json.load(urllib.request.urlopen(req, timeout=60))["result"]["response"])

def _read_gemini(jpg):
    key = _secret("GEMINI_API_KEY")
    if not key: return None
    body = {"contents": [{"parts": [{"text": _prompt()}, {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpg).decode()}}]}], "generationConfig": {"response_mime_type": "application/json"}}
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key={key}", json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.loads(json.load(urllib.request.urlopen(req, timeout=60))["candidates"][0]["content"]["parts"][0]["text"])

def read_photo(data: bytes):
    if not (_secret("CF_API_TOKEN") or _secret("GEMINI_API_KEY")):
        return None, "Photo reading is not available on this server. Choose the options by hand: it takes a minute."
    try: jpg = _small_jpeg(data)
    except Exception: return None, "Could not open this image. Try a JPG or PNG, or choose the options by hand."
    errs = []
    for fn in (_read_cloudflare, _read_gemini):
        try:
            r = fn(jpg)
            if isinstance(r, dict) and r.get("garment") in GARMENTS:
                return r, "Photo read by an AI service. This is a rough guess: check every option below against the photo and change what is wrong."
        except Exception as e:
            errs.append(fn.__name__[6:] + ":" + type(e).__name__ + ":" + str(e)[:80])
            continue
    return None, "The AI could not read this photo (or today's free limit is used up). Choose the options by hand. [" + "; ".join(errs) + "]"

st.title("Photo to Pattern (beta)")
st.info("Beta: a free tool that drafts a printable sewing pattern (SVG, PDF, DXF) from the garment type and options you pick (a photo can suggest the options, approximately). Always sew a test garment first. Tell us what is wrong using the feedback form at the bottom.")
st.markdown("**1.** Add a photo (reference, optional). **2.** Check or change what will be drawn. **3.** Pick a size or enter your measurements (height, bust, waist, hips are enough). **4.** Make the pattern and print it at 100%. "
            "**Draft quality: always sew a test garment first.** Engine: GarmentCode (MIT, ETH Zurich).")

if "read" not in st.session_state: st.session_state.read = {}
left, right = st.columns(2)
with left:
    st.subheader("1. Photo")
    up = st.file_uploader("Photo of the garment", type=["jpg", "jpeg", "png"])
    if up:
        st.image(up, width=280)
        st.caption("Photo mode: the photo is sent to a free AI service (Cloudflare Workers AI, or Google Gemini as backup) to guess the garment type and style. The result is approximate: check every option below and change what is wrong. Do not upload photos of people or anything private.")
        if st.button("Read photo automatically"):
            d, msg = read_photo(up.getvalue()); st.session_state.read = d or {}; st.info(msg)
    r = st.session_state.read
    st.subheader("2. What will be drawn")
    g_default = r.get("garment") if r.get("garment") in GARMENTS else "Blouse (fitted)"
    garment = st.selectbox("Garment type", GARMENTS, index=GARMENTS.index(g_default))
    body = st.radio("Body model", ["female", "male"], horizontal=True)
    _pf = engine.FIT_FROM_PHOTO.get(r.get("fit"), r.get("fit"))
    _fd = _pf if _pf in engine.FITS else engine.FIT_DEFAULT.get(garment, "Regular")
    fit_c = st.radio("Fit (ease)", list(engine.FITS), index=list(engine.FITS).index(_fd), horizontal=True, key="fit_" + garment)
    fabric = st.radio("Fabric", ["Woven", "Knit (stretch)"], horizontal=True)
    _ease0 = max(0, engine.FITS[fit_c] - (4 if fabric.startswith("Knit") else 0))
    ease_cm = st.number_input("Ease at the bust/chest in cm (extra room added to the body measurement; you can change it)", 0.0, 40.0, float(_ease0), 1.0, key=f"ease_{garment}_{fit_c}_{fabric[:3]}")
    st.caption("Ease = room to move. Typical for tops: Fitted 4, Regular 8, Loose 14, Coat 18 cm over the bust. Knit fabric needs about 4 cm less. This is our own rule of thumb, not a standard.")
    opts = {}
    st.caption("Reliability: " + engine.STATUS.get(garment, "Approximate"))
    if garment in engine.UPPER:
        combo = engine.PRESETS[garment].get("meta.bottom")
        if combo:
            length = engine.PRESETS[garment]["shirt.length"]
        else:
            length = st.slider("Top length (1.2 waist, 1.9 hip, 2.5 tunic, 3.5 maxi)", 0.8, 3.5, float(engine.PRESETS[garment].get("shirt.length", r.get("shirt_length", 1.9))), 0.05)
        sleeve = st.slider("Sleeve length (0 sleeveless, 0.3 short, 1.0 long)", 0.0, 1.2, float(r.get("sleeve", 0.0 if engine.PRESETS[garment].get("sleeve.sleeveless") else engine.PRESETS[garment].get("sleeve.length", 0.3))), 0.05)
        neck = st.selectbox("Neckline", NECKS, index=NECKS.index(r["neck"]) if r.get("neck") in NECKS else 1)
        depth = st.slider("Neckline depth (deeper than 1.0 breaks the draft)", 0.3, 1.0, min(1.0, max(0.3, float(r.get("neck_depth", 0.5 if garment in ("Jacket (approx.)", "Coat (approx.)") else 0.9)))), 0.05)
        bdepth = st.slider("Back neckline depth (0 = normal high back neck, higher = deeper)", 0.0, 0.8, 0.1, 0.05)
        opts = {"shirt.length": length, "__ease_cm__": ease_cm, "collar.f_collar": neck, "collar.fc_depth": depth, "collar.bc_depth": bdepth}
        opts.update({"sleeve.sleeveless": True} if sleeve <= 0.05 else {"sleeve.sleeveless": False, "sleeve.length": sleeve})
        if combo in ("Skirt2", "PencilSkirt"):
            key = "skirt.length" if combo == "Skirt2" else "pencil-skirt.length"
            opts[key] = st.slider("Skirt length (0.35 mini, 0.55 knee, 0.95 maxi)", 0.2, 0.95, float(engine.PRESETS[garment].get(key, 0.55)), 0.05)
        if combo == "Pants":
            opts["pants.width"] = st.slider("Trouser leg width", 0.9, 1.3, 1.0, 0.05)
        st.markdown(f"*Will draw:* {garment}, {fit_c.lower()} (+{ease_cm:g} cm ease), {fabric.lower()}, {neck.replace('NeckHalf','')} neckline.")
    elif garment == engine.CAPE:
        cf = st.radio("Cape fullness", ["Full circle (360 degrees)", "Three quarter (270)", "Half circle (180)"], horizontal=True)
        clen = st.slider("Cape length in cm, from the neck down (60 short, 90 hip, 130 long)", 30, 160, 80, 5)
        chood = st.checkbox("Add a hood (approximate shape)", value=False)
        opts = {"__cape__": {"fraction": {"F": 1.0, "T": 0.75, "H": 0.5}[cf[0]], "length": clen, "hood": chood}}
        st.caption("Plain geometry: the neck opening is sized from the neck circumference (enter it under More measurements, otherwise about 38% of the bust). Wider circles need wider fabric: a full-circle cape needs about 3 m of 150 cm fabric.")
    elif garment in ("Trousers", "Shorts"):
        pw = st.slider("Trouser width", 0.9, 1.3, float(r.get("trouser_width", 1.0)), 0.05)
        pl = st.slider("Length (1.0 = standard)", 0.3, 1.1, 1.0, 0.05)
        opts = {"pants.width": pw, "pants.length": pl * (0.45 if garment == "Shorts" else 1.0)}
    else:
        sl = st.slider("Skirt length", 0.1, 0.8, float(r.get("skirt_length", 0.35)), 0.05)
        opts = {"skirt.length": sl} if garment == "Skirt (flared)" else ({"pencil-skirt.length": sl} if garment == "Skirt (straight)" else {})

    # ---- style variants (all from GarmentCode options; each tagged Solid / Approximate; none sewn-tested) ----
    vstat = []
    collar_style = "None"
    with st.expander("Style variants (optional)"):
        st.caption("Solid = draws a clean, normal shape. Approximate = draws, but check it carefully on a test garment.")
        pre = engine.PRESETS[garment]
        if garment in engine.UPPER:
            collar_style = st.selectbox("Collar (drawn as extra pieces, sized to the neckline)", engine.COLLARS, index=engine.COLLARS.index(r["collar"]) if r.get("collar") in engine.COLLARS else 0)
            if collar_style != "None": vstat.append(("Collar: " + collar_style, "Approximate"))
            bn = st.selectbox("Back neckline", ["Same as front"] + NECKS, format_func=lambda x: x.replace("NeckHalf", ""))
            opts["collar.b_collar"] = neck if bn == "Same as front" else bn
            vstat.append(("Front neckline " + neck.replace("NeckHalf", ""), NECK_STATUS[neck]))
            if bn != "Same as front": vstat.append(("Back neckline " + bn.replace("NeckHalf", ""), NECK_STATUS[bn]))
            if sleeve > 0.05:
                ah = st.selectbox("Armhole / sleeve cap", ["ArmholeCurve", "ArmholeAngle", "ArmholeSquare"], format_func=lambda x: {"ArmholeCurve": "Curved (default)", "ArmholeAngle": "Angled", "ArmholeSquare": "Square"}[x])
                ew = st.slider("Sleeve opening (0.2 narrow, 1.0 normal, 2.0 wide / bell)", 0.2, 2.0, 1.0, 0.1)
                opts.update({"sleeve.armhole_shape": ah, "sleeve.end_width": ew})
                if ah != "ArmholeCurve" or ew != 1.0: vstat.append(("Sleeve cap / opening", "Approximate"))
            cut = st.radio("Body cut", ["As the garment type", "Fitted (darts, waist-length bodice only)", "Loose (straight)"], horizontal=True)
            if cut.startswith("Fitted"): opts["meta.upper"] = "FittedShirt"
            if cut.startswith("Loose"): opts["meta.upper"] = "Shirt"
            if cut != "As the garment type": vstat.append((cut, "Solid"))
            if (opts.get("meta.upper") or pre.get("meta.upper")) == "FittedShirt":
                if st.checkbox("Strapless bodice"):
                    opts.update({"shirt.strapless": True, "sleeve.sleeveless": True}); vstat.append(("Strapless", "Approximate"))
        skirt_like = ("Skirt" in garment) or (garment in engine.UPPER and pre.get("meta.bottom") in ("Skirt2", "PencilSkirt", "SkirtCircle"))
        if skirt_like:
            shape = st.selectbox("Skirt shape", list(SKIRT_SHAPES))
            if SKIRT_SHAPES[shape]:
                b, lkey, stt = SKIRT_SHAPES[shape]
                opts["meta.bottom"] = b
                opts[lkey] = st.slider("Skirt length for this shape (0.35 mini, 0.55 knee, 0.95 maxi)", 0.2, 0.95, 0.55, 0.05)
                if b == "SkirtLevels": opts["levels-skirt.num_levels"] = st.slider("Number of tiers", 2, 5, 3)
                if b == "GodetSkirt": opts["godet-skirt.num_inserts"] = st.select_slider("Number of godets", [4, 6, 8, 10, 12], 6)
                vstat.append(("Skirt shape: " + shape, stt))
            if shape in ("As chosen above", "Straight (pencil)") and (garment == "Skirt (straight)" or shape.startswith("Straight")):
                fs = st.slider("Front slit (0 none, 0.4 about knee)", 0.0, 0.8, 0.0, 0.1); bs = st.slider("Back slit", 0.0, 0.8, 0.0, 0.1)
                if fs or bs:
                    opts.update({"pencil-skirt.front_slit": fs, "pencil-skirt.back_slit": bs}); vstat.append(("Slit", "Approximate"))
        if (garment not in engine.UPPER) or pre.get("meta.bottom") in ("Pants",):
            if pre.get("meta.wb", "x") is not None and garment not in engine.UPPER and garment != engine.CAPE:
                wb = st.selectbox("Waistband", ["StraightWB", "FittedWB", None], format_func=lambda x: {"StraightWB": "Straight", "FittedWB": "Fitted (shaped)", None: "None (raw waist edge)"}[x])
                opts["meta.wb"] = wb
        if garment in ("Trousers", "Shorts") or pre.get("meta.bottom") == "Pants":
            fl = st.slider("Leg flare (0.5 tapered, 1.0 straight, 1.2 flared)", 0.5, 1.2, 1.0, 0.05); opts["pants.flare"] = fl
            if fl != 1.0: vstat.append(("Leg flare", "Solid"))
    if vstat: st.caption("Variants chosen: " + "; ".join(f"{a} [{b}]" for a, b in vstat))

    # ---- exact length in cm (solved per size against the body) ----
    LKEY = {"PencilSkirt": "pencil-skirt.length", "Skirt2": "skirt.length", "SkirtCircle": "flare-skirt.length", "AsymmSkirtCircle": "flare-skirt.length",
            "SkirtManyPanels": "flare-skirt.length", "SkirtLevels": "levels-skirt.length", "GodetSkirt": "skirt.length"}
    pre_ = engine.PRESETS[garment]; bot = opts.get("meta.bottom", pre_.get("meta.bottom")); cmspec = None
    if garment in engine.UPPER and not pre_.get("meta.bottom") and (opts.get("meta.upper") or pre_.get("meta.upper")) != "FittedShirt": cmspec = ("Top length in cm (shoulder to hem)", "shirt.length", 0.8, 3.5, 65)
    elif bot in LKEY: cmspec = ("Skirt length in cm (waist to hem)", LKEY[bot], 0.2, 0.95, 60)
    elif garment == "Trousers": cmspec = ("Trouser outer length in cm (waist to hem, about 105 max)", "pants.length", 0.2, 1.1, 100)
    elif garment == "Shorts": cmspec = ("Shorts outer length in cm (waist to hem)", "pants.length", 0.2, 0.6, 45)
    if cmspec:
        if st.checkbox("Set the length in cm (fitted to each size's body)"):
            cmv = st.number_input(cmspec[0], 15, 130, cmspec[4])
            opts["__cm__"] = {"key": cmspec[1], "cm": float(cmv), "lo": cmspec[2], "hi": cmspec[3]}
            st.caption("The length is solved for each size separately. If it hits the limit of the draft, the info line shows the length actually drafted.")
with right:
    st.subheader("3. Sizes and measurements")
    chart = engine.SIZES[body]
    picked = st.multiselect("Sizes to generate (women EU 32-54, men XS-3XL; kids not supported)", list(chart), default=[engine.DEFAULT_PICK[body]])
    st.caption("Edit the numbers if you want your own measurements (cm).")
    rows = [{"size": k, "height": v[0], "bust/chest": v[1], "waist": v[2], "hips": v[3]} for k, v in chart.items() if k in picked]
    edited = st.data_editor(rows, num_rows="fixed", key=f"sz_{body}_{'_'.join(picked)}")
    with st.expander("More measurements (optional, cm)"):
        st.caption("Leave 0 to use our estimate from the height. Enter what you measured on the body: the draft is stretched or shortened to match (limited to about 25 to 30 percent from average). These apply to every size row above.")
        mx_sleeve = st.number_input("Sleeve length (shoulder tip to wrist)", 0, 90, 0)
        mx_back = st.number_input("Back waist length (nape of the neck to the waist)", 0, 70, 0)
        mx_hipd = st.number_input("Hip depth (waist to the fullest part of the hips)", 0, 40, 0)
        mx_neck = st.number_input("Neck circumference (used by the cape)", 0, 60, 0)
    custom = st.checkbox("Add my own size row")
    extra = []
    if custom:
        c = st.columns(4)
        extra = [("Mine", st.number_input("height", 100, 230, 168), st.number_input("bust/chest", 60, 180, 90), st.number_input("waist", 50, 170, 72), st.number_input("hips", 60, 180, 96))]
    seam = st.slider("Seam allowance (cm). Standard is 1 cm. 0 = none. The dashed red line is the cutting line, the black line is the sewing line.", 0.0, 3.0, 1.0, 0.5)
    hemc = st.slider("Hem allowance (cm, extra on the bottom edge; 0 = none)", 0.0, 8.0, 3.0, 0.5)
    is_top = garment in engine.UPPER
    facing = st.checkbox("Add neck facing pieces", value=is_top) if is_top else False
    lining = st.checkbox("Add lining pieces (copies of the main pieces in lining fabric; makes the sheet bigger)", value=False) if garment != "Trousers" and garment != "Shorts" else False
    paper = st.radio("Paper size", list(engine.PAPERS), horizontal=True)
    go = st.button("Make pattern", type="primary")
    if go:
        sizes = {r_["size"]: dict(height=r_["height"], bust=r_["bust/chest"], waist=r_["waist"], hips=r_["hips"]) for r_ in edited}
        for n, h, b, w, hp in extra: sizes[n] = dict(height=h, bust=b, waist=w, hips=hp)
        _mx = {k: v for k, v in (("sleeve", mx_sleeve), ("back_len", mx_back), ("hip_depth", mx_hipd), ("neck", mx_neck)) if v}
        for _n in sizes: sizes[_n].update(_mx)
        if not sizes: st.error("Pick at least one size."); st.stop()
        with st.spinner("Drafting..."):
            try:
                prev, z, info = engine.build(garment, opts, body, sizes, seam, tempfile.mkdtemp(), paper, fabric, hemc, facing, lining, collar_style)
            except Exception as e:
                st.error("Could not build this exact combination (the draft engine failed). Try a shallower neckline, a different cut or length, then Make pattern again. Details: " + str(e)[:120]); st.stop()
        st.session_state.result = (prev, open(z, "rb").read(), info)
        st.session_state.ctx = {"garment": garment, "body": body, "fit": fit_c, "ease_cm": ease_cm, "fabric": fabric, "seam_cm": seam, "hem_cm": hemc, "facing": facing, "lining": lining, "paper": paper, "sizes": list(sizes), "options": {k: str(v) for k, v in opts.items()}}
    if "result" in st.session_state:
        prev, zbytes, info = st.session_state.result
        st.image(prev, caption="Preview of the first size (files are real scale)")
        st.text(info)
        st.download_button("Download zip (SVG, tiled PDF, DXF, AAMA/ASTM DXF for Gerber, guide)", zbytes, "pattern_files.zip", "application/zip")
st.caption("Limits: simple garment families only (no pockets, cuffs, collar styles other than the three drawn ones (stand+leaf, mandarin band, flat), pleats, vents, lapels; lining and neck facing are plain copies/strips of the main pieces, not tailored). Dresses, jumpsuit, kaftan and coat are drafted from GarmentCode parts: see the Reliability line per garment. No wrap dress, no kids sizes yet. Sizes are typical values you can edit, not a standard. Grading = a fresh draft per size, not point-by-point rules. DXF opens in most CAD/pattern software; the AAMA/ASTM DXF (millimetres, one block per piece, numbered layers) is checked for structure but still untested with Gerber AccuMark. In AccuMark import it as ASTM/AAMA DXF, metric (mm), scale 1:1, and choose the storage area first. Notches are points on layer 4; the boundary on layer 1 is the cut line (with seam allowance) and layer 14 is the sew line.")


# ---------------- feedback (private: stored server-side, not shown to other testers) ----------------
import datetime, secrets as _sec
def _fb_conf():
    repo, tok = _secret("FEEDBACK_REPO"), _secret("FEEDBACK_TOKEN")
    return (repo, tok) if repo and tok else None
def _fb_put(repo, token, path, data):
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/contents/{path}", method="PUT",
        data=json.dumps({"message": "feedback", "content": base64.b64encode(data).decode()}).encode(),
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "photo-to-pattern"})
    urllib.request.urlopen(req, timeout=60).read()
def _fb_save(conf, text, files, ctx, contact):
    repo, token = conf
    folder = "feedback/" + datetime.datetime.utcnow().strftime("%Y%m%d-%H%M%S") + "-" + _sec.token_hex(3)
    md = "# Feedback\n\n" + (text.strip() or "(no text)") + "\n\n## Contact (optional)\n" + (contact.strip() or "-") + "\n\n## Context\n```json\n" + json.dumps(ctx or {}, indent=1) + "\n```\n"
    _fb_put(repo, token, folder + "/feedback.md", md.encode())
    for i, (name, data) in enumerate(files):
        safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in name)[:60] or "file"
        _fb_put(repo, token, f"{folder}/{i+1}_{safe}", data)
    return folder

st.divider()
st.subheader("Send feedback")
conf = _fb_conf()
st.caption("Tell us what is wrong or what to fix: type, attach a photo/file, and/or send a voice note. Feedback goes to a private inbox: other testers cannot see it. Do not include anything secret.")
if not conf:
    st.info("Feedback sending is not switched on yet on this server. Please try again later.")
with st.form("fb", clear_on_submit=True):
    fb_text = st.text_area("What happened? What should be different?", height=120)
    fb_files = st.file_uploader("Photos or files (optional)", accept_multiple_files=True)
    fb_voice_up = st.file_uploader("Voice note file (optional)", type=["mp3", "m4a", "wav", "ogg", "aac", "webm"], key="fb_vu")
    fb_rec = st.audio_input("Or record a voice note (optional)") if hasattr(st, "audio_input") else None
    fb_contact = st.text_input("How can we reach you? (optional)")
    fb_go = st.form_submit_button("Send feedback", disabled=not conf)
if fb_go and conf:
    items = [(f.name, f.getvalue()) for f in (fb_files or [])]
    if fb_voice_up: items.append((fb_voice_up.name, fb_voice_up.getvalue()))
    if fb_rec: items.append(("recording.wav", fb_rec.getvalue()))
    if not (fb_text.strip() or items): st.warning("Write something or attach a file first.")
    elif sum(len(d) for _, d in items) > 25_000_000: st.error("Too big (25 MB max in total).")
    else:
        try:
            _fb_save(conf, fb_text, items, st.session_state.get("ctx"), fb_contact); st.success("Thank you, feedback sent.")
        except Exception as e:
            st.error("Could not send feedback right now. Please try again later.")
