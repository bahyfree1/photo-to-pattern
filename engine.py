"""Pattern engine: design options + measurements -> pieces -> SVG / A4 PDF / DXF, with sizes and seam allowance.
Pattern geometry by GarmentCode (MIT, ETH Zurich), shipped in vendor_GarmentCode.b64.txt."""
import os, sys, io, re, yaml, zipfile, tempfile, shutil, math
HERE = os.path.dirname(os.path.abspath(__file__))
GC = os.path.join(HERE, "vendor", "GarmentCode")
if not os.path.isdir(GC):  # GarmentCode ships as base64 text (tar+xz) so the repo is plain-text files only
    import base64, lzma, tarfile, io as _io
    _b = open(os.path.join(HERE, "vendor_GarmentCode.b64.txt")).read().replace("\n", "")
    tarfile.open(fileobj=_io.BytesIO(lzma.decompress(base64.b64decode(_b)))).extractall(os.path.join(HERE, "vendor"))
sys.path.insert(0, GC)
os.chdir(GC)
from pathlib import Path
from assets.garment_programs.meta_garment import MetaGarment
from assets.bodies.body_params import BodyParameters
from svgpathtools import svg2paths, Path as SPath
import cairosvg, ezdxf
from shapely.geometry import Polygon
from PIL import Image, ImageDraw
Image.MAX_IMAGE_PIXELS = None

BODIES = {"neutral": "mean_all", "male": "mean_male", "female": "mean_female"}
PRESETS = {
  "T-shirt":        {"meta.upper": "Shirt", "meta.bottom": None, "sleeve.sleeveless": False, "sleeve.length": 0.3, "shirt.length": 1.9},
  "Shirt (loose)":  {"meta.upper": "Shirt", "meta.bottom": None, "sleeve.sleeveless": False, "sleeve.length": 1.0, "shirt.length": 1.9},
  "Blouse (fitted)":{"meta.upper": "FittedShirt", "meta.bottom": None, "sleeve.sleeveless": False, "sleeve.length": 0.9, "shirt.length": 2.0},
  "Jacket (approx.)":{"meta.upper": "Shirt", "meta.bottom": None, "sleeve.sleeveless": False, "sleeve.length": 1.0, "shirt.width": 1.2, "shirt.length": 1.9},
  "Trousers":       {"meta.upper": None, "meta.bottom": "Pants", "meta.wb": "StraightWB", "pants.length": 1.0},
  "Shorts":         {"meta.upper": None, "meta.bottom": "Pants", "meta.wb": "StraightWB", "pants.length": 0.45},
  "Skirt (straight)":{"meta.upper": None, "meta.bottom": "PencilSkirt", "meta.wb": "StraightWB"},
  "Skirt (flared)": {"meta.upper": None, "meta.bottom": "Skirt2", "meta.wb": "StraightWB", "skirt.length": 0.35, "skirt.flare": 1.2},
}
UPPER = ("T-shirt", "Shirt (loose)", "Blouse (fitted)", "Jacket (approx.)")
# Typical size tables (cm), editable in the UI. Rough industry-style values, not a standard.
SIZES = {
  "female": {"XS": (160, 80, 62, 86), "S": (164, 84, 66, 90), "M": (168, 90, 72, 96), "L": (170, 98, 80, 104), "XL": (172, 106, 88, 112), "XXL": (174, 114, 96, 120)},
  "male":   {"S": (172, 92, 80, 94), "M": (176, 100, 88, 100), "L": (180, 108, 96, 106), "XL": (183, 116, 104, 112), "XXL": (186, 124, 112, 118), "3XL": (188, 132, 120, 124)},
}

def _setkey(design, dotted, val):
    node = design
    parts = dotted.split(".")
    for p in parts[:-1]: node = node[p]
    node[parts[-1]]["v"] = val

def make_svg(garment, opts, body_name, meas, workdir):
    """Returns path to the real-scale SVG (cm) with one path per piece."""
    d = yaml.safe_load(open(os.path.join(GC, "assets/design_params/default.yaml")))["design"]
    for k, v in {**PRESETS[garment], **opts}.items(): _setkey(d, k, v)
    by = yaml.safe_load(open(os.path.join(GC, f"assets/bodies/{BODIES[body_name]}.yaml")))
    b = by["body"]
    h = meas.get("height")
    if h:
        r = h / b["height"]
        for k in ("height","arm_length","waist_line","hips_line","bust_line","crotch_hip_diff","armscye_depth","head_l","vert_bust_line","waist_over_bust_line"):
            b[k] *= r
    for k in ("bust","waist","hips"):
        if meas.get(k):
            r = meas[k] / b[k]; b[k] = meas[k]
            if k == "bust": b["underbust"] *= r
    bf = os.path.join(workdir, "body.yaml"); yaml.safe_dump(by, open(bf, "w"))
    piece = MetaGarment(garment, BodyParameters(bf), d)
    pattern = piece.assembly()
    folder = pattern.serialize(Path(workdir), tag="", to_subfolder=False, with_3d=False, with_text=False, view_ids=False, with_printable=True)
    return os.path.join(str(folder), f"{garment}_print_pattern.svg")

def _bbox(p):
    x0, x1, y0, y1 = p.bbox(); return x0, y0, x1, y1

def _rot_min(p):
    x0, y0, x1, y1 = _bbox(p); c = complex((x0+x1)/2, (y0+y1)/2); best = None
    for a in range(0, 180, 3):
        q = p.rotated(a, c); bx0, by0, bx1, by1 = _bbox(q); area = (bx1-bx0)*(by1-by0)
        if best is None or area < best[0]: best = (area, q)
    return best[1]

def _poly(p, n=200):
    pts = []
    for seg in p:
        for i in range(n // max(1, len(p)) + 2): 
            z = seg.point(i / (n // max(1, len(p)) + 1)); pts.append((z.real, z.imag))
    return pts

def pieces_from_svg(svg, seam_cm=0.0):
    paths, _ = svg2paths(svg)
    out = []
    for p in paths:
        q = _rot_min(p); x0, y0, x1, y1 = _bbox(q)
        q = q.translated(complex(-x0, -y0))
        poly = _poly(q)
        sa = None
        if seam_cm > 0:
            g = Polygon(poly).buffer(0).buffer(seam_cm, join_style=2, mitre_limit=3)
            sa = list(g.exterior.coords)
        out.append({"path": q, "poly": poly, "sa": sa})
    return out

def pack(pieces, width, gap=2.5, seam=0.0):
    ps = []
    for pc in pieces:
        pts = pc["sa"] or pc["poly"]
        xs = [x for x, y in pts]; ys = [y for x, y in pts]
        ps.append((pc, min(xs), min(ys), max(xs)-min(xs), max(ys)-min(ys)))
    ps.sort(key=lambda t: -t[4])
    x = y = rowh = 0; placed = []
    for pc, mx, my, w, h in ps:
        if x + w > width and x > 0: x = 0; y += rowh + gap; rowh = 0
        placed.append((pc, x - mx, y - my, w, h, x, y)); x += w + gap; rowh = max(rowh, h)
    return placed, max(width, max(p[5]+p[3] for p in placed)), y + rowh

def layout_svg(pieces, width, seam_cm, label, dst):
    placed, W, H = pack(pieces, width, seam=seam_cm)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.2f}cm" height="{H:.2f}cm" viewBox="0 0 {W:.2f} {H:.2f}">']
    for i, (pc, dx, dy, w, h, px, py) in enumerate(placed, 1):
        o.append(f'<path d="{pc["path"].translated(complex(dx, dy)).d()}" fill="none" stroke="black" stroke-width="0.08"/>')
        if pc["sa"]:
            pts = " ".join(f"{x+dx:.2f},{y+dy:.2f}" for x, y in pc["sa"])
            o.append(f'<polygon points="{pts}" fill="none" stroke="#c00" stroke-width="0.06" stroke-dasharray="0.6 0.4"/>')
        o.append(f'<text x="{px + w/2:.1f}" y="{py + h/2:.1f}" font-size="1.6" fill="grey" text-anchor="middle">{label} #{i}</text>')
    o.append("</svg>"); open(dst, "w").write("\n".join(o))
    return placed, W, H

def best_layout(pieces, seam_cm, label, dst):
    best = None
    for w in (38, 57, 76, 95):
        _, W, H = layout_svg(pieces, w, seam_cm, label, dst)
        n = len(range(0, math.ceil(W/19))) * len(range(0, math.ceil(H/27.7)))
        if best is None or n < best[0]: best = (n, w)
    return layout_svg(pieces, best[1], seam_cm, label, dst)

def tile_pdf(svg_path, pdf_path, dpi=100, margin_cm=1.0):
    txt = open(svg_path).read()
    w = float(re.search(r'width="([\d.]+)cm"', txt).group(1)); h = float(re.search(r'height="([\d.]+)cm"', txt).group(1))
    px = lambda cm: int(round(cm / 2.54 * dpi))
    png = cairosvg.svg2png(bytestring=txt.encode(), output_width=px(w), output_height=px(h), background_color="white")
    im = Image.open(io.BytesIO(png)).convert("L")
    pw, ph = px(21.0), px(29.7); m = px(margin_cm); cw, chh = pw - 2*m, ph - 2*m
    pages = []
    cols = -(-im.width // cw); rows = -(-im.height // chh)
    for r in range(rows):
        for c in range(cols):
            crop = im.crop((c*cw, r*chh, c*cw+cw, r*chh+chh))
            if crop.getextrema()[0] > 250: continue
            page = Image.new("L", (pw, ph), 255); page.paste(crop, (m, m))
            d = ImageDraw.Draw(page); d.rectangle((m, m, pw-m, ph-m), outline=170)
            d.text((m+5, ph-m+5), f"row {r+1} col {c+1}  (print at 100%, tape tiles together)", fill=0)
            if not pages:
                d.rectangle((m+10, ph-m-px(11), m+10+px(10), ph-m-px(1)), outline=0, width=2)
                d.text((m+20, ph-m-px(6)), "10 x 10 cm: check after printing", fill=0)
            pages.append(page)
    pages[0].save(pdf_path, save_all=True, append_images=pages[1:], resolution=dpi)
    return len(pages)

def write_dxf(placed, dst):
    doc = ezdxf.new("R2010", setup=True); doc.units = ezdxf.units.CM; msp = doc.modelspace()
    doc.layers.add("CUT", color=7); doc.layers.add("SEAM_ALLOWANCE", color=1)
    for i, (pc, dx, dy, *_r) in enumerate(placed, 1):
        msp.add_lwpolyline([(x+dx, -(y+dy)) for x, y in pc["poly"]], close=True, dxfattribs={"layer": "CUT"})
        if pc["sa"]:
            msp.add_lwpolyline([(x+dx, -(y+dy)) for x, y in pc["sa"]], close=True, dxfattribs={"layer": "SEAM_ALLOWANCE"})
    doc.saveas(dst)

def write_aama(placed, dst, garment, size):
    """AAMA/ASTM-style DXF (R12, layer 1 = piece outline, 7 = seam allowance, 8 = text, 14 = grain line).
    NOT verified against Gerber AccuMark in this build: if it does not import, use the plain DXF."""
    doc = ezdxf.new("R12"); msp = doc.modelspace()
    for i, (pc, dx, dy, w, h, px, py) in enumerate(placed, 1):
        pts = [(x+dx, -(y+dy)) for x, y in pc["poly"]]
        msp.add_polyline2d(pts, close=True, dxfattribs={"layer": "1"})
        if pc["sa"]:
            msp.add_polyline2d([(x+dx, -(y+dy)) for x, y in pc["sa"]], close=True, dxfattribs={"layer": "7"})
        cx, cy = px + w/2, -(py + h/2)
        msp.add_line((cx, cy - h/4), (cx, cy + h/4), dxfattribs={"layer": "14"})
        for j, t in enumerate((f"Piece Name: {garment}_{i}", f"Size: {size}", "Quantity: 1", "Annotation: cut 1 (check grain)")):
            msp.add_text(t, dxfattribs={"layer": "8", "height": 1.0, "insert": (cx - 6, cy - 2 - j*1.4)})
    doc.saveas(dst)

def build(garment, opts, body_name, sizes, seam_cm, outdir):
    """sizes: dict name -> dict(height,bust,waist,hips). Returns (preview_png, zip_path, info)."""
    os.makedirs(outdir, exist_ok=True)
    zpath = os.path.join(outdir, "pattern_files.zip"); zf = zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED)
    first = None; info = []
    for name, meas in sizes.items():
        wd = tempfile.mkdtemp(dir=outdir)
        svg = make_svg(garment, opts, body_name, meas, wd)
        pcs = pieces_from_svg(svg, seam_cm)
        slug = re.sub(r"[^A-Za-z0-9]+", "_", garment).strip("_") + "_" + name
        sv = os.path.join(outdir, slug + ".svg")
        placed, W, H = best_layout(pcs, seam_cm, name, sv)
        pdf = os.path.join(outdir, slug + "_A4.pdf"); n = tile_pdf(sv, pdf)
        dxf = os.path.join(outdir, slug + ".dxf"); write_dxf(placed, dxf)
        aama = os.path.join(outdir, slug + "_AAMA.dxf"); write_aama(placed, aama, slug, name)
        for f in (sv, pdf, dxf, aama): zf.write(f, os.path.basename(f))
        info.append(f"{name}: {n} A4 pages, {len(pcs)} pieces")
        if first is None:
            first = os.path.join(outdir, "preview.png")
            cairosvg.svg2png(url=sv, write_to=first, output_width=700, background_color="white")
        shutil.rmtree(wd, ignore_errors=True)
    zf.close()
    return first, zpath, "\n".join(info)
