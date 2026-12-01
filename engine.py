"""Pattern engine: design options + measurements -> pieces -> SVG / A4 PDF / DXF, with sizes and seam allowance.
Pattern geometry by GarmentCode (MIT, ETH Zurich), shipped in vendor_GarmentCode.b64.txt."""
import os, sys, io, re, cmath, yaml, zipfile, tempfile, shutil, math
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
  "Blouse (fitted)":{"meta.upper": "Shirt", "meta.bottom": None, "sleeve.sleeveless": False, "sleeve.length": 0.9, "shirt.length": 1.9},
  "Jacket (approx.)":{"meta.upper": "Shirt", "meta.bottom": None, "sleeve.sleeveless": False, "sleeve.length": 1.0, "shirt.width": 1.2, "shirt.length": 1.9},
  "Trousers":       {"meta.upper": None, "meta.bottom": "Pants", "meta.wb": "StraightWB", "pants.length": 1.0},
  "Shorts":         {"meta.upper": None, "meta.bottom": "Pants", "meta.wb": "StraightWB", "pants.length": 0.45},
  "Skirt (straight)":{"meta.upper": None, "meta.bottom": "PencilSkirt", "meta.wb": "StraightWB"},
  "Skirt (circle)": {"meta.upper": None, "meta.bottom": "SkirtCircle", "meta.wb": "StraightWB"},
  "Skirt (flared)": {"meta.upper": None, "meta.bottom": "Skirt2", "meta.wb": "StraightWB", "skirt.length": 0.35, "skirt.flare": 1.2},
}
PRESETS.update({
 "Dress (fitted, knee)":  {"meta.upper":"FittedShirt","meta.bottom":"PencilSkirt","meta.wb":None,"sleeve.sleeveless":True,"shirt.length":1.2,"pencil-skirt.length":0.5},
 "Dress (A-line)":        {"meta.upper":"FittedShirt","meta.bottom":"Skirt2","meta.wb":None,"sleeve.sleeveless":True,"shirt.length":1.2,"skirt.length":0.55,"skirt.flare":12},
 "Dress (maxi)":          {"meta.upper":"FittedShirt","meta.bottom":"Skirt2","meta.wb":None,"sleeve.sleeveless":False,"sleeve.length":0.3,"shirt.length":1.2,"skirt.length":0.95,"skirt.flare":12},
 "Dress (shift, loose)":  {"meta.upper":"Shirt","meta.bottom":None,"meta.wb":None,"sleeve.sleeveless":False,"sleeve.length":0.3,"shirt.length":2.9,"shirt.width":1.15},
 "Dress (circle skirt)":  {"meta.upper":"FittedShirt","meta.bottom":"SkirtCircle","meta.wb":None,"sleeve.sleeveless":True,"shirt.length":1.2},
 "Dress (strapless)":     {"meta.upper":"FittedShirt","meta.bottom":"Skirt2","meta.wb":None,"shirt.strapless":True,"sleeve.sleeveless":True,"shirt.length":1.2,"skirt.length":0.6,"skirt.flare":12},
 "Jumpsuit":              {"meta.upper":"FittedShirt","meta.bottom":"Pants","meta.wb":None,"sleeve.sleeveless":True,"shirt.length":1.2,"pants.length":1.0},
 "Kaftan - abaya (loose, long)": {"meta.upper":"Shirt","meta.bottom":None,"meta.wb":None,"sleeve.sleeveless":False,"sleeve.length":1.0,"shirt.length":3.5,"shirt.width":1.3,"shirt.flare":1.5},
 "Coat (approx.)":        {"meta.upper":"Shirt","meta.bottom":None,"meta.wb":None,"sleeve.sleeveless":False,"sleeve.length":1.0,"shirt.length":2.7,"shirt.width":1.3},
})
UPPER = tuple(k for k, v in PRESETS.items() if v.get("meta.upper"))
# Honest status of each garment (shown in the app): how far to trust the draft.
STATUS = {"T-shirt": "Solid", "Shirt (loose)": "Solid", "Blouse (fitted)": "Solid", "Trousers": "Solid", "Shorts": "Solid",
          "Skirt (straight)": "Solid", "Skirt (flared)": "Solid", "Skirt (circle)": "Solid",
          "Dress (fitted, knee)": "Good, test in toile", "Dress (A-line)": "Good, test in toile", "Dress (maxi)": "Good, test in toile",
          "Dress (circle skirt)": "Good, test in toile", "Dress (strapless)": "Approximate (needs boning/lining by you)",
          "Dress (shift, loose)": "Approximate (a long loose top)", "Jumpsuit": "Approximate (check crotch/rise on a toile)",
          "Kaftan - abaya (loose, long)": "Approximate (a long loose shape, no front opening/hood)", "Coat (approx.)": "Approximate (no lapels, lining or collar)",
          "Jacket (approx.)": "Approximate"}


CAPE = "Cape (circle, optional hood)"
PRESETS[CAPE] = {"meta.upper": None, "meta.bottom": None, "meta.wb": None, "cape": True}
STATUS[CAPE] = "Solid for the circle (plain geometry); the hood is approximate"

def _arc(r, a0, a1, n=48):
    return [(r * math.sin(a0 + (a1 - a0) * i / n), r * math.cos(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]

def _mk_piece(coords, name, note, seam_cm, hem_cm, hem_pts=None, ang=0.0, label_pad=0.0):
    """Piece from a closed polygon (cm). Seam allowance by offset; hem allowance extra on hem_pts."""
    from shapely.geometry import LineString
    xs = [x for x, y in coords]; ys = [y for x, y in coords]
    coords = [(x - min(xs), y - min(ys)) for x, y in coords]
    if hem_pts is not None: hem_pts = [(x - min(xs), y - min(ys)) for x, y in hem_pts]
    base = Polygon(coords).buffer(0)
    sa = None
    if seam_cm > 0 or hem_cm > 0:
        g = base.buffer(seam_cm, join_style=2, mitre_limit=3) if seam_cm > 0 else base
        if hem_cm > 0 and hem_pts:
            g = _largest(g.union(LineString(hem_pts).buffer(hem_cm + seam_cm, cap_style=2, join_style=2))) or g
        sa = list(g.exterior.coords)
    return {"path": _poly_path(coords), "poly": list(base.exterior.coords), "sa": sa, "ang": ang, "name": name, "notches": [], "note": note, "label_pad": label_pad}

def cape_pieces(meas, cape, seam_cm, hem_cm, lining=False):
    """Circle cape from plain geometry: inner radius = (neck + 2 cm ease) / (2*pi*fraction); two pieces joined at the centre back."""
    f = float(cape.get("fraction", 1.0)); L = float(cape.get("length", 80))
    neck = float(cape.get("neck") or meas.get("neck") or round(0.38 * meas["bust"]))
    r = (neck + 2.0) / (2 * math.pi * f); R = r + L; th = math.pi * f
    outer = _arc(R, 0, th); inner = _arc(r, th, 0)
    pcs = [_mk_piece(outer + inner, "cape half 1 (centre back on the straight edge)", "cut 1, main fabric", seam_cm, hem_cm, hem_pts=outer, ang=0.0)]
    pcs.append(dict(pcs[0], name="cape half 2", note="cut 1, main fabric"))
    pcs[0]["note"] = "cut 1, main fabric"
    if cape.get("hood"):
        hw = 28.0; hh = 36.0; rr = 13.0
        nw = max(14.0, (neck + 4.0) / 2)
        pts = [(0, 0), (nw, 0), (hw, 0.3 * hh)]
        pts += [(hw - rr + rr * math.cos(math.radians(a)), hh - rr + rr * math.sin(math.radians(a))) for a in range(0, 91, 6)]
        pts += [(0, hh)]
        pts = [(x, -y) for x, y in pts]   # neck edge at the bottom of the sheet
        pcs.append(_mk_piece(pts, "hood side", "cut 2, main fabric (mirror one)", seam_cm, 0, ang=0.0))
    if lining:
        extra = []
        for pc in pcs:
            ls = None
            if seam_cm > 0:
                ls = list(Polygon(pc["poly"]).buffer(seam_cm, join_style=2, mitre_limit=3).exterior.coords)
            extra.append(dict(pc, sa=ls, name="lining " + pc["name"], note="cut in lining fabric"))
        pcs += extra
    return pcs, f"circle cape: neck {neck:g} cm, inner radius {r:.1f} cm, outer radius {R:.0f} cm, {int(f*360)} degrees"


COLLARS = ["None", "Shirt collar (stand + leaf)", "Mandarin / band collar", "Flat collar (Peter Pan)"]

def _curve(x0, x1, y_end, y_mid, n=24):
    """Smooth line from (x0,y_end) to (x1,y_end) sagging to y_mid in the middle (cm)."""
    return [(x0 + (x1 - x0) * i / n, y_end + (y_mid - y_end) * math.sin(math.pi * i / n)) for i in range(n + 1)]

def collar_pieces(neck_cm, style, seam_cm):
    """Drawn collar pieces from the real neckline length (cm). Plain drafting geometry, approximate: check on a toile.
    Collar stand: sewn to the neckline, shaped so its neck edge curves. Collar leaf: sewn to the top of the stand."""
    N = max(30.0, float(neck_cm)); ov = 1.5   # 1.5 cm button overlap each end for band styles
    pcs = []
    if style.startswith("Shirt") or style.startswith("Mandarin"):
        bh = 3.5 if style.startswith("Shirt") else 4.0
        L = N + 2 * ov
        bottom = _curve(0, L, 0.0, 0.0)  # placeholder, replaced below
        # neck edge (bottom) curves down toward the middle, top edge curves less: gives the usual curved band
        bot = [(x, bh + 0.0 + y) for x, y in _curve(0, L, 0.0, 1.2)]            # sewn to the neckline
        top = [(x, y) for x, y in _curve(0, L, 0.0, 0.5)]                       # top edge, shorter curve
        top = list(reversed(top))
        poly = [(x, y) for x, y in bot] + top
        pcs.append(_mk_piece(poly, "collar stand (band)" if style.startswith("Shirt") else "mandarin collar band",
                             "cut 2 + 1 interfacing", seam_cm, 0.0, ang=0.0, label_pad=6.0))
    if style.startswith("Shirt"):
        L = N + 1.0; bh = 4.5; fh = 7.5            # leaf height at the back and at the front point
        half = L / 2
        # top (outer) edge: back centre height bh, front point at fh. Bottom (stand) edge: slight curve.
        pts = []
        pts += [(x, y) for x, y in [(0, 0)]]
        # lower edge, left to right with a gentle curve
        low = _curve(0, L, 0.0, 0.9)
        pts = [(x, y) for x, y in low]
        # right front point, top edge back along to the left front point
        pts += [(L + 1.0, fh), ]
        mid = [(L - (L * i / 24), bh + 0.0 + 0.7 * math.sin(math.pi * i / 24) * 0.0) for i in range(1, 24)]
        # top edge: dip to bh in the middle, rising to fh at both ends
        mid = [(L * (1 - i / 24), fh - (fh - bh) * math.sin(math.pi * i / 24) ** 0.7) for i in range(1, 24)]
        pts += mid
        pts += [(-1.0, fh)]
        pcs.append(_mk_piece(pts, "collar leaf (top collar)", "cut 2 + 1 interfacing", seam_cm, 0.0, ang=0.0, label_pad=6.0))
    if style.startswith("Flat"):
        L = N + 1.0; w = 6.5; gap = 0.0
        # Peter Pan: two halves joined at the back; drawn as one curved strip (cut 2 on fold is not used): full length, rounded front ends
        n = 28
        inner = [(L * i / n, 0.8 * math.sin(math.pi * i / n)) for i in range(n + 1)]
        outer = []
        for i in range(n + 1):
            x = L * i / n
            wy = w - 1.5 * abs(2 * i / n - 1) ** 2          # shallower in the middle, rounded at the front ends
            outer.append((x, 0.8 * math.sin(math.pi * i / n) + wy))
        poly = inner + list(reversed(outer))
        pcs.append(_mk_piece(poly, "flat collar (Peter Pan)", "cut 2 + 1 interfacing", seam_cm, 0.0, ang=0.0, label_pad=6.0))
    return pcs

# Typical size tables (cm), editable in the UI. Rough industry-style values, not a standard.
def _eu_women():
    out = {}
    for n in range(32, 56, 2):
        out[f"EU {n}"] = (160 + min(14, (n-32)//2*1.5), 80 + (n-34)*2 if False else 76 + (n-32)*2, 58 + (n-32)*2, 82 + (n-32)*2)
    return out
SIZES = {
  "female": {k: tuple(round(x) for x in v) for k, v in _eu_women().items()},
  "male": {"XS": (170, 86, 72, 90), "S": (174, 94, 80, 96), "M": (178, 102, 88, 102), "L": (182, 110, 96, 108),
           "XL": (185, 118, 104, 114), "XXL": (187, 126, 112, 120), "3XL": (189, 134, 120, 126)},
}
DEFAULT_PICK = {"female": "EU 38", "male": "M"}
# Ease = extra cm added to the bust/chest circumference (our own typical values, editable in the UI).
FITS = {"Fitted": 4, "Regular": 8, "Loose": 14, "Coat": 18}
FIT_FROM_PHOTO = {"Relaxed": "Loose", "Oversized": "Coat"}
FIT_DEFAULT = {"T-shirt": "Regular", "Shirt (loose)": "Loose", "Blouse (fitted)": "Regular", "Jacket (approx.)": "Loose",
               "Dress (shift, loose)": "Loose", "Kaftan - abaya (loose, long)": "Coat", "Coat (approx.)": "Coat"}
PAPERS = {"A4": (21.0, 29.7), "US Letter": (21.59, 27.94), "A3": (29.7, 42.0)}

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
    # optional extra measurements: scale the engine's value by (your cm / our typical cm for this height). Our own typical ratios.
    h0 = meas.get("height") or b["height"]
    for mk, ref, keys in (("sleeve", 0.355, ("arm_length",)), ("back_len", 0.255, ("waist_line", "waist_over_bust_line")), ("hip_depth", 0.115, ("hips_line",))):
        if meas.get(mk):
            ratio = min(1.3, max(0.75, meas[mk] / (ref * h0)))
            for k in keys: b[k] *= ratio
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
        if best is None or area < best[0]: best = (area, q, a)
    return best[1], best[2]

def _poly(p, n=200):
    pts = []
    for seg in p:
        for i in range(n // max(1, len(p)) + 2): 
            z = seg.point(i / (n // max(1, len(p)) + 1)); pts.append((z.real, z.imag))
    return pts


def _match_panels(paths, spec):
    """Match each SVG path to its GarmentCode panel (exact vertex match, y flipped). Returns list of (panel_name or None)."""
    def nrm(pts):
        mx = min(p[0] for p in pts); my = min(p[1] for p in pts); return [(x-mx, y-my) for x, y in pts]
    out, used = [], set()
    for p in paths:
        segs = nrm([(s.start.real, s.start.imag) for s in p]); hit = None
        for n, pan in spec["panels"].items():
            if n in used or len(pan["edges"]) != len(p): continue
            v = pan["vertices"]
            st = nrm([(v[e["endpoints"][0]][0], -v[e["endpoints"][0]][1]) for e in pan["edges"]])
            if all(abs(a[0]-b[0]) < 0.2 and abs(a[1]-b[1]) < 0.2 for a, b in zip(segs, st)): hit = n; break
        if hit: used.add(hit)
        out.append(hit)
    return out

NICE = {"ftorso": "front bodice", "btorso": "back bodice", "skirt_front": "skirt front", "skirt_back": "skirt back"}
def _nice(n):
    if not n: return ""
    side = "left " if n.startswith("left_") else "right " if n.startswith("right_") else ""
    base = n.split("_", 1)[1] if side else n
    return (side + NICE.get(base, base.replace("_", " "))).strip()

def _notches(q, panel, spec, min_len=10.0):
    """Notch ticks (x, y, nx, ny) at the middle of long edges that are sewn to ANOTHER piece. Outward normal (n) points away from the piece."""
    edges = set()
    for a, b in spec["stitches"]:
        if a["panel"] != b["panel"]:
            for s in (a, b):
                if s["panel"] == panel: edges.add(s["edge"])
    xs = [c.real for seg in q for c in (seg.start,)]; ys = [c.imag for seg in q for c in (seg.start,)]
    cx, cy = sum(xs)/len(xs), sum(ys)/len(ys); out = []
    for k in sorted(edges):
        if k >= len(q): continue
        seg = q[k]
        if seg.length() < min_len: continue
        z = seg.point(0.5); t = seg.unit_tangent(0.5); nx, ny = t.imag, -t.real
        if (z.real - cx) * nx + (z.imag - cy) * ny < 0: nx, ny = -nx, -ny
        out.append((z.real, z.imag, nx, ny))
    return out

def _free_edges(panel, spec):
    """Edge indexes of a panel that are not stitched to anything (hem, neckline, cuff)."""
    used = set()
    for a, b in spec["stitches"]:
        for s_ in (a, b):
            if s_["panel"] == panel: used.add(s_["edge"])
    return [k for k in range(len(spec["panels"][panel]["edges"])) if k not in used]

def _edge_pts(seg, n=24):
    return [(seg.point(i / n).real, seg.point(i / n).imag) for i in range(n + 1)]

def _largest(g):
    if g.is_empty: return None
    if g.geom_type == "MultiPolygon": g = max(g.geoms, key=lambda x: x.area)
    return g if g.geom_type == "Polygon" else None

def _poly_path(coords):
    from svgpathtools import Line
    pts = [complex(x, y) for x, y in coords]
    return SPath(*[Line(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts)) if pts[i] != pts[(i + 1) % len(pts)]])


def _narrow_neck(q, pname, spec, k, T, cur_pts):
    """Collar shirts need a smaller neck hole than a tee. Re-cut one torso piece's neckline to a classic collar neck for neck circumference T (cm):
    half-width T/6+0.5, front drop T/6+1.5, back drop 2.0, with the shoulder line extended (so the front and back shoulder seams still match).
    Returns (new polygon coords, new neck curve points) or None if the shape is not what we expect."""
    from shapely.ops import unary_union
    pan = spec["panels"][pname]; v = pan["vertices"]; ed = pan["edges"]
    e0, e1 = ed[k]["endpoints"]
    p0, p1 = v[e0], v[e1]
    # B = centre-front/back end (smaller |x| in the panel), A = shoulder end
    b_is_start = abs(p0[0]) < abs(p1[0])
    seg = q[k]
    Bz, Az = (seg.start, seg.end) if b_is_start else (seg.end, seg.start)
    n = len(q)
    # neighbour edges: at B the centre line, at A the shoulder
    def other_end(edge_idx, z):
        s_, e_ = q[edge_idx].start, q[edge_idx].end
        return e_ if abs(s_ - z) < 1e-6 else s_ if abs(e_ - z) < 1e-6 else None
    cf = sh = None
    for j in range(n):
        if j == k: continue
        if abs(q[j].start - Bz) < 1e-4 or abs(q[j].end - Bz) < 1e-4: cf = j
        if abs(q[j].start - Az) < 1e-4 or abs(q[j].end - Az) < 1e-4: sh = j
    if cf is None or sh is None: return None
    Cz = other_end(cf, Bz); Sz = other_end(sh, Az)
    if Cz is None or Sz is None: return None
    u = Bz - Cz; u /= abs(u)
    ab = Az - Bz; along = (ab * u.conjugate()).real          # component along u
    perp = ab - along * u; a_old = abs(perp); vv = perp / a_old
    w = Sz - Az; w /= abs(w)
    wv = (w * vv.conjugate()).real
    if wv < 0.3 or a_old < 3: return None
    front = "ftorso" in pname
    a_new = T / 6.0 + 0.5; d_new = (T / 6.0 + 1.5) if front else 2.0
    if a_new >= a_old - 0.3: return None
    sft = (a_old - a_new) / wv
    A2 = Az - w * sft                                         # shoulder line extended toward the centre
    along2 = ((A2 - Bz) * u.conjugate()).real
    B2 = Bz + u * (along2 - d_new)
    if (B2 - Bz) * u.conjugate() == 0 or ((B2 - Bz) * u.conjugate()).real < 0.2: return None   # new neckline must sit above the old one
    # new neck curve B2 -> A2 : quarter ellipse (bulging down/inward)
    cur = [B2 + vv * a_new * math.sin(t) + u * d_new * (1 - math.cos(t)) for t in [i * math.pi / 2 / 24 for i in range(25)]]
    # centre end of the curve must sit on the centre line (it does: B2 is on it) and end at A2 (a_new across, d_new up)
    old = [seg.point(i / 24) for i in range(25)]
    if not b_is_start: old = old[::-1]                         # old[0] = B ... old[-1] = A
    region = [(c.real, c.imag) for c in cur] + [(c.real, c.imag) for c in reversed(old)]  # A2..B2 side then back along the old curve
    # region: B2 -> A2 (new curve), A2 -> A (top), A -> B (old curve reversed), B -> B2 (centre line)
    region = [(c.real, c.imag) for c in cur] + [(Az.real, Az.imag)] + [(c.real, c.imag) for c in reversed(old)] + [(Bz.real, Bz.imag)]
    g = Polygon(cur_pts).buffer(0).union(Polygon(region).buffer(0.001)).buffer(0.002).buffer(-0.002)
    g = _largest(g)
    if g is None: return None
    newlen = sum(abs(cur[i + 1] - cur[i]) for i in range(24))
    return list(g.exterior.coords), newlen

def pieces_from_svg(svg, seam_cm=0.0, hem_cm=0.0, facing=False, lining=False, facing_cm=6.0, collar_T=None):
    """Main pieces + optional hem allowance (extra on the bottom edge), neck facings and lining copies."""
    paths, _ = svg2paths(svg)
    out = []
    import glob, json
    specs = glob.glob(os.path.join(os.path.dirname(svg), "*_specification.json"))
    spec = json.load(open(specs[0]))["pattern"] if specs else None
    names = _match_panels(paths, spec) if spec else [None] * len(paths)
    extra = []
    for p, pname in zip(paths, names):
        q, ang = _rot_min(p); x0, y0, x1, y1 = _bbox(q)
        q = q.translated(complex(-x0, -y0))
        poly = _poly(q)
        base = Polygon(poly).buffer(0)
        sa = None; hem_edge = None; neck_edges = []
        if spec and pname:
            try:
                free = [k for k in _free_edges(pname, spec) if k < len(q)]
                pan = spec["panels"][pname]; v = pan["vertices"]
                def ymean(k):
                    e = pan["edges"][k]["endpoints"]; return (v[e[0]][1] + v[e[1]][1]) / 2
                if free:
                    low = min(free, key=ymean)
                    if q[low].length() > 8: hem_edge = low
                    if "torso" in pname:
                        neck_edges = [k for k in free if k != low]
            except Exception: pass
        new_path = None; neck_len_new = None
        if collar_T and neck_edges and spec and pname and "torso" in pname:
            try:
                res = _narrow_neck(q, pname, spec, neck_edges[0], collar_T, poly)
                if res:
                    npoly, neck_len_new = res
                    base = Polygon(npoly).buffer(0).simplify(0.03); poly = list(base.exterior.coords)
                    new_path = _poly_path(poly[:-1])
            except Exception: new_path = None; neck_len_new = None
        if seam_cm > 0 or (hem_cm > 0 and hem_edge is not None):
            g = base.buffer(seam_cm, join_style=2, mitre_limit=3) if seam_cm > 0 else base
            if hem_cm > 0 and hem_edge is not None:
                from shapely.geometry import LineString
                strip = LineString(_edge_pts(q[hem_edge])).buffer(hem_cm + seam_cm, cap_style=2, join_style=2)
                g = _largest(g.union(strip)) or g
            sa = list(g.exterior.coords)
        notches = []
        try:
            if spec and pname: notches = _notches(q, pname, spec)
        except Exception: notches = []
        pc = {"path": new_path or q, "poly": poly, "sa": sa, "ang": ang, "name": _nice(pname), "notches": notches}
        try: pc["neck_len"] = neck_len_new if neck_len_new else sum(q[k].length() for k in neck_edges)
        except Exception: pc["neck_len"] = 0.0
        pc["neck_narrowed"] = bool(neck_len_new)
        out.append(pc)
        if facing and neck_edges:
            try:
                from shapely.geometry import LineString
                from shapely.ops import unary_union
                band = unary_union([LineString(_edge_pts(q[k])).buffer(facing_cm, cap_style=2) for k in neck_edges])
                fg = _largest(base.intersection(band))
                if fg is not None and fg.area > 30:
                    fg = fg.simplify(0.05)
                    fsa = _largest(fg.buffer(seam_cm, join_style=2, mitre_limit=3)) if seam_cm > 0 else None
                    extra.append({"path": _poly_path(list(fg.exterior.coords)[:-1]), "poly": list(fg.exterior.coords), "sa": list(fsa.exterior.coords) if fsa else None,
                                  "ang": ang, "name": "neck facing " + _nice(pname), "notches": [], "note": "cut 1 in main fabric + interfacing"})
            except Exception: pass
        if lining:
            ls = None
            if seam_cm > 0: ls = list(base.buffer(seam_cm, join_style=2, mitre_limit=3).exterior.coords)
            extra.append({"path": q, "poly": poly, "sa": ls, "ang": ang, "name": "lining " + _nice(pname), "notches": notches, "note": "cut 1 in lining fabric"})
    return out + extra

def grain(pc):
    """Grainline = the original vertical direction of the piece, rotated with the piece. Returns (cx, cy, dx, dy) in piece coords."""
    xs = [x for x, y in pc["poly"]]; ys = [y for x, y in pc["poly"]]
    cx, cy = (min(xs)+max(xs))/2, (min(ys)+max(ys))/2
    w, h = max(xs)-min(xs), max(ys)-min(ys)
    d = 1j * cmath.exp(1j * math.radians(pc["ang"]))
    if min(w, h) < 8:   # thin strip (waistband, tie): grain along its long side
        d = 1 if w >= h else 1j
    L = min(0.4 * max(w, h), 25.0)
    try:
        from shapely.geometry import Point
        pg = Polygon(pc["poly"]).buffer(0)
        while L > 2.0 and not (pg.contains(Point(cx + d.real*L, cy + d.imag*L)) and pg.contains(Point(cx - d.real*L, cy - d.imag*L))): L *= 0.85
    except Exception: pass
    return cx, cy, d.real * L, d.imag * L

def pack(pieces, width, gap=2.5, seam=0.0):
    ps = []
    for pc in pieces:
        pts = pc["sa"] or pc["poly"]
        xs = [x for x, y in pts]; ys = [y for x, y in pts]
        ps.append((pc, min(xs), min(ys), max(xs)-min(xs), max(ys)-min(ys) + pc.get('label_pad', 0.0)))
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
        for (nx0, ny0, nnx, nny) in pc.get("notches", []):
            o.append(f'<line x1="{nx0+dx:.2f}" y1="{ny0+dy:.2f}" x2="{nx0+dx+nnx*0.8:.2f}" y2="{ny0+dy+nny*0.8:.2f}" stroke="black" stroke-width="0.12"/>')
        gx, gy, gdx, gdy = grain(pc); gx += dx; gy += dy
        o.append(f'<line x1="{gx-gdx:.2f}" y1="{gy-gdy:.2f}" x2="{gx+gdx:.2f}" y2="{gy+gdy:.2f}" stroke="#036" stroke-width="0.1"/>')
        for sgn in (1, -1):   # arrow heads
            tx, ty = gx + sgn*gdx, gy + sgn*gdy; ux, uy = -sgn*gdx, -sgn*gdy; n = math.hypot(ux, uy) or 1; ux, uy = ux/n, uy/n
            o.append(f'<polyline points="{tx+ (ux*1.2 - uy*0.5):.2f},{ty + (uy*1.2 + ux*0.5):.2f} {tx:.2f},{ty:.2f} {tx + (ux*1.2 + uy*0.5):.2f},{ty + (uy*1.2 - ux*0.5):.2f}" fill="none" stroke="#036" stroke-width="0.1"/>')
        import textwrap
        note = pc.get("note", "cut 1").replace("cut 1 in ", "cut 1: ").replace("main fabric + interfacing", "main fabric + interf.")
        fs = 1.0; nch = max(8, int((w - 1.0) / (fs * 0.6)))
        lines = textwrap.wrap(f"#{i} {pc.get('name','')}", nch) + textwrap.wrap(note, nch) + ["grain line"]
        pad = pc.get('label_pad', 0.0)
        ty = (py + h - pad + 1.8) if pad else py + h / 2 + 2.0
        bw = min(w - 0.6, max(len(l_) for l_ in lines) * fs * 0.6 + 0.6)
        o.append(f'<rect x="{px + w/2 - bw/2:.1f}" y="{ty - 1.1:.1f}" width="{bw:.1f}" height="{len(lines)*1.25 + 0.3:.1f}" fill="white" fill-opacity="0.9"/>')
        for k, ln in enumerate(lines):
            col = "#036" if ln == "grain line" else "#444"
            o.append(f'<text x="{px + w/2:.1f}" y="{ty + k*1.25:.1f}" font-size="{fs}" text-anchor="middle" fill="{col}">{ln}</text>')
    o.append("</svg>"); open(dst, "w").write("\n".join(o))
    return placed, W, H

def best_layout(pieces, seam_cm, label, dst, paper="A4"):
    best = None
    PW, PH = PAPERS[paper]
    for k in (2, 3, 4, 5):
        w = k * (PW - 2)
        _, W, H = layout_svg(pieces, w, seam_cm, label, dst)
        n = math.ceil(W/(PW-2)) * math.ceil(H/(PH-2))
        if best is None or n < best[0]: best = (n, w)
    return layout_svg(pieces, best[1], seam_cm, label, dst)

def tile_pdf(svg_path, pdf_path, dpi=100, margin_cm=1.0, paper="A4"):
    txt = open(svg_path).read()
    w = float(re.search(r'width="([\d.]+)cm"', txt).group(1)); h = float(re.search(r'height="([\d.]+)cm"', txt).group(1))
    while dpi > 40 and (max(w, h) / 2.54 * dpi > 20000 or w * h / 6.45 * dpi * dpi > 120e6): dpi -= 10   # very large sheets: lower resolution, same physical size
    px = lambda cm: int(round(cm / 2.54 * dpi))
    png = cairosvg.svg2png(bytestring=txt.encode(), output_width=px(w), output_height=px(h), background_color="white")
    im = Image.open(io.BytesIO(png)).convert("L")
    PW, PH = PAPERS[paper]; pw, ph = px(PW), px(PH); m = px(margin_cm); cw, chh = pw - 2*m, ph - 2*m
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
    doc.layers.add("CUT", color=7); doc.layers.add("SEAM_ALLOWANCE", color=1); doc.layers.add("NOTCH", color=3)
    for i, (pc, dx, dy, *_r) in enumerate(placed, 1):
        msp.add_lwpolyline([(x+dx, -(y+dy)) for x, y in pc["poly"]], close=True, dxfattribs={"layer": "CUT"})
        if pc["sa"]:
            msp.add_lwpolyline([(x+dx, -(y+dy)) for x, y in pc["sa"]], close=True, dxfattribs={"layer": "SEAM_ALLOWANCE"})
        for (a, b, nx, ny) in pc.get("notches", []):
            msp.add_line((a+dx, -(b+dy)), (a+dx+nx*0.8, -(b+dy+ny*0.8)), dxfattribs={"layer": "NOTCH"})
    doc.saveas(dst)

def fabric_length(pieces, seam_cm):
    """Rough fabric length (cm) for 110/140/150 cm wide fabric: pieces packed in rows, +10 percent."""
    out = {}
    for fw in (110, 140, 150):
        try:
            placed, W, H = pack(pieces, fw - 2)
            out[fw] = round(H * 1.1 + 10, -1)
        except Exception: out[fw] = None
    return out

STEPS = {
 "cape": ["Cut the two cape halves and the hood pieces (grain line along the centre back, straight edge).", "Sew the two halves together at the centre back.",
          "Sew the hood pieces together along the curved back edge, then sew the hood neck edge to the cape neck edge, matching the centre backs (the hood is approximate: pin it on first).",
          "Finish the front opening edges and the neck/hood edge with a narrow hem or facing; add a hook, ties or a toggle at the neck.",
          "Hang the cape for 24 hours (a circle drops on the bias), level the hem, then hem it. Press."],
 "top": ["Cut all pieces from the fabric (grain line parallel to the selvedge). Add seam allowance if the pieces were printed without it.",
         "Mark darts and notches, sew the darts (if any) and press them toward the centre.", "Sew the shoulder seams, right sides together.",
         "Finish the neckline edge (bias binding, facing or a narrow hem).", "Sew the sleeves into the armholes (or set the sleeve in flat, then close the side seams).",
         "Sew the side seams and the sleeve seams in one pass, matching the underarm.", "Hem the sleeves and the bottom edge. Press everything."],
 "trousers": ["Cut all pieces (grain line parallel to the selvedge).", "Sew the darts on the front and back pieces.", "Sew the inseams, then the side seams.",
              "Sew the crotch seam from front to back in one line.", "Attach the waistband, add the closure (zip, button or elastic).", "Hem the legs. Press."],
 "skirt": ["Cut all pieces (grain line parallel to the selvedge).", "Sew the darts (if any) and the side seams, leaving an opening for a zip if needed.",
           "Attach the waistband and add the closure.", "Let a flared or circle skirt hang for 24 hours, then level and hem it. Press."],
}
def guide_text(garment, size, pcs, seam_cm, fabric, meas, hem_cm=0.0, facing=False, lining=False):
    kind = "cape" if "Cape" in garment else "trousers" if garment in ("Trousers", "Shorts", "Jumpsuit") else "skirt" if "Skirt" in garment else "top"
    lines = [f"{garment} - size {size}  (height {meas.get('height')}, bust {meas.get('bust')}, waist {meas.get('waist')}, hips {meas.get('hips')} cm)",
             f"Fabric type: {fabric}.  Seam allowance: {seam_cm} cm" + (" (dashed red line in the files)" if seam_cm else " (NOT included: add it when cutting)"), "",
             "DRAFT PATTERN: sew a test garment (toile) in cheap fabric first.", "",
             f"Hem allowance: {hem_cm} cm extra on the bottom edge (the black line is the finished hem fold; fold up to it)." if hem_cm else "Hem allowance: none (add it when cutting).",
             "Neck facing pieces are included (cut in main fabric, iron interfacing on them, sew to the neckline, turn inside, understitch)." if facing else "",
             "Lining pieces are included (cut in lining fabric). Make lining about 2 cm shorter than the outer hem and sew it in at the neckline/armholes; no vents, pockets or closure details are drafted." if lining else "",
             "Collar pieces are included (cut in main fabric, iron interfacing on one layer of each, sew the layers right sides together, turn, press, then sew the stand to the neckline and the leaf to the stand). The neckline was re-cut smaller for the collar. Collar drafting is approximate: test it on a toile." if any("collar" in (p_.get("name") or "") or "mandarin" in (p_.get("name") or "") for p_ in pcs) else "",
             "Note: darts/pockets/vents/linings other than the pieces listed here are not drafted.", "", "PIECES (cut 1 of each as drawn; left and right pieces are drawn separately)"]
    for i, pc in enumerate(pcs, 1):
        xs = [x for x, y in pc["poly"]]; ys = [y for x, y in pc["poly"]]
        lines.append(f"  #{i}: about {max(xs)-min(xs):.0f} x {max(ys)-min(ys):.0f} cm")
    fl = fabric_length(pcs, seam_cm)
    lines += ["", "FABRIC (rough estimate, includes 10 percent, check against your layout):"] + [f"  {w} cm wide fabric: about {l:.0f} cm" for w, l in fl.items() if l]
    lines += ["", "NOTIONS: thread; zip, buttons or elastic for the closure if your design needs one.", "", "STEPS"] + [f"  {i}. {t}" for i, t in enumerate(STEPS[kind], 1)]
    lines += ["", "PRINTING: print the PDF at 100 percent (no scaling) and check the 10 x 10 cm square on page 1. Tape the pages together, row by row."]
    return "\n".join(lines)

def _ascii(t, n=None):
    t = re.sub(r"[^A-Za-z0-9 _.,;:()+/-]", "", str(t).encode("ascii", "ignore").decode()).strip()
    return t[:n] if n else t

def write_astm(pcs, dst, style, size, seam_cm=0.0, size_of=None):
    """DXF-AAMA / ASTM D6673 style file for Gerber AccuMark import (millimetres).
    DXF R12, written through ezdxf's Gerber exporter. One block per piece, numbered layers:
    1 = cut line (closed), 14 = sew line (only when there is seam allowance), 7 = grain, 4 = notch points, 15 = annotation.
    Style System Text and Piece System Text on layer 1. NOT verified against Gerber AccuMark in this build."""
    from ezdxf.addons import gerber_D6673
    import datetime
    doc = ezdxf.new("R12"); msp = doc.modelspace()
    now = datetime.datetime.now()
    sst = [f"Style Name: {_ascii(style, 20)}", f"Creation Date: {now:%d-%m-%Y}", f"Creation Time: {now:%H:%M}",
           "Author: photo2pattern;;1.0", f"Sample Size: {_ascii(size)}", "Grade Rule Table: ", "Units: METRIC",
           "ASTM/D13 Proposal 1 Version: 15", "Curve Tolerance: 0.25"]
    for k, t in enumerate(sst):
        msp.add_text(t, dxfattribs={"layer": "1", "height": 4, "insert": (0, -k * 6)})
    used = set()
    for i, pc in enumerate(pcs, 1):
        cut = pc["sa"] or pc["poly"]
        net = pc["poly"] if pc["sa"] else None
        ox = min(x for x, y in cut); oy = max(y for x, y in cut)
        T = lambda x, y: (round((x - ox) * 10, 2), round((oy - y) * 10, 2))
        base = _ascii(pc.get("name") or "piece").replace(" ", "_")[:16] or "piece"
        if size_of:   # nested multi-size file: size name in the piece name
            sz = _ascii(size_of[i-1]).replace(" ", "")[:6]
            nm = f"{base[:19-len(sz)]}_{sz}"
            k = 2
            while nm in used: nm = f"{base[:17-len(sz)]}{k}_{sz}"; k += 1
        else:
            nm = f"{base}_{i}"[:20]
        used.add(nm)
        blk = doc.blocks.new(nm)
        def poly(pts):
            p = [T(x, y) for x, y in pts]
            if p[0] != p[-1]: p.append(p[0])
            return p
        blk.add_polyline2d(poly(cut)[:-1], close=True, dxfattribs={"layer": "1"})
        if net: blk.add_polyline2d(poly(net)[:-1], close=True, dxfattribs={"layer": "14"})
        gx, gy, gdx, gdy = grain(pc)
        blk.add_line(T(gx - gdx, gy - gdy), T(gx + gdx, gy + gdy), dxfattribs={"layer": "7"})
        d = seam_cm if pc["sa"] else 0.0
        for (a, b, nx, ny) in pc.get("notches", []):
            blk.add_point(T(a + nx * d, b + ny * d), dxfattribs={"layer": "4"})
        mat = "Lining" if "lining" in (pc.get("name") or "") else "Main fabric"
        cx, cy = T(gx, gy)
        pst = [f"Piece Name: {nm}", "Quantity: 1,0", "Rotation: 0", "Flip: N", "Tilt: 0", "Fold: N", f"Material: {mat}"]
        for k, t in enumerate(pst):
            blk.add_text(t, dxfattribs={"layer": "1", "height": 4, "insert": (cx + 5, cy - k * 6)})
        note = _ascii(pc.get("note") or "")
        if note: blk.add_text(note[:60], dxfattribs={"layer": "15", "height": 4, "insert": (cx + 5, cy - 7 * 6 - 6)})
        msp.add_blockref(nm, (0, 0))
    gerber_D6673.export_file(doc, dst)

def check_astm(path, pcs):
    """Read the file back and verify structure. Returns (ok, message)."""
    d = ezdxf.readfile(path)
    blocks = [b for b in d.blocks if not b.name.startswith("*")]
    if len(blocks) != len(pcs): return False, f"{len(blocks)} blocks for {len(pcs)} pieces"
    for b, pc in zip(blocks, pcs):
        cut = pc["sa"] or pc["poly"]
        lay = {}
        for e in b: lay.setdefault(e.dxf.layer, []).append(e)
        for need in ("1", "7"):
            if need not in lay: return False, f"{b.name}: layer {need} missing"
        bnd = [e for e in lay["1"] if e.dxftype() == "POLYLINE"]
        if len(bnd) != 1 or not bnd[0].is_closed: return False, f"{b.name}: boundary not one closed polyline"
        pts = [v.dxf.location for v in bnd[0].vertices]
        w = max(p.x for p in pts) - min(p.x for p in pts); h = max(p.y for p in pts) - min(p.y for p in pts)
        ew = (max(x for x, y in cut) - min(x for x, y in cut)) * 10; eh = (max(y for x, y in cut) - min(y for x, y in cut)) * 10
        if abs(w - ew) > 0.5 or abs(h - eh) > 0.5: return False, f"{b.name}: size {w:.1f}x{h:.1f} mm, expected {ew:.1f}x{eh:.1f}"
        if sum(1 for e in lay["1"] if e.dxftype() == "TEXT" and e.dxf.text.startswith("Piece Name:")) != 1: return False, f"{b.name}: piece text missing"
        if len(b.name) > 20: return False, f"{b.name}: name over 20 characters"
    txt = open(path, errors="ignore").read()
    if "Units: METRIC" not in txt or "Style Name:" not in txt: return False, "style text missing"
    return True, f"{len(blocks)} pieces, mm, closed cut lines, grain lines, piece and style text present"


def _tallest_cm(garment, opts, body_name, meas):
    wd = tempfile.mkdtemp()
    try:
        svg = make_svg(garment, opts, body_name, meas, wd)
        paths, _ = svg2paths(svg)
        return max((_bbox(p)[3] - _bbox(p)[1]) for p in paths)
    finally: shutil.rmtree(wd, ignore_errors=True)

def solve_length(garment, opts, body_name, meas, key, target_cm, lo, hi):
    """Find the GarmentCode length fraction (opts[key]) whose tallest piece is target_cm tall for THIS body (linear solve + check)."""
    a, b = lo + (hi - lo) * 0.3, lo + (hi - lo) * 0.7
    ha = _tallest_cm(garment, {**opts, key: a}, body_name, meas); hb = _tallest_cm(garment, {**opts, key: b}, body_name, meas)
    if abs(hb - ha) < 1e-6: return a, ha
    x = a + (target_cm - ha) * (b - a) / (hb - ha); x = min(max(x, lo), hi)
    return x, _tallest_cm(garment, {**opts, key: x}, body_name, meas)

def build(garment, opts, body_name, sizes, seam_cm, outdir, paper="A4", fabric="Woven", hem_cm=0.0, facing=False, lining=False, collar="None"):
    """sizes: dict name -> dict(height,bust,waist,hips). Returns (preview_png, zip_path, info)."""
    os.makedirs(outdir, exist_ok=True)
    zpath = os.path.join(outdir, "pattern_files.zip"); zf = zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED)
    first = None; info = []
    all_pcs, all_sz = [], []
    for name, meas in sizes.items():
        wd = tempfile.mkdtemp(dir=outdir)
        o = dict(opts); note = ""
        spec = o.pop("__cm__", None)
        ease = o.pop("__ease_cm__", None)
        if ease is not None and meas.get("bust"):
            o["shirt.width"] = round(1.0 + max(0.0, float(ease)) / float(meas["bust"]), 4)
        if spec:
            x, got = solve_length(garment, o, body_name, meas, spec["key"], spec["cm"], spec["lo"], spec["hi"])
            o[spec["key"]] = x; note = f" (length target {spec['cm']:.0f} cm, drafted {got:.0f} cm)"
        if PRESETS[garment].get("cape"):
            pcs, cinfo = cape_pieces(meas, o.get("__cape__", {}), seam_cm, hem_cm, lining); note = " (" + cinfo + ")"
        else:
            svg = make_svg(garment, o, body_name, meas, wd)
            want_collar = bool(collar and collar != "None" and garment in UPPER)
            T = None
            if want_collar:
                T = (float(meas["neck"]) + 1.5) if meas.get("neck") else round(0.355 * meas["bust"] + 3.0, 1)
            pcs = pieces_from_svg(svg, seam_cm, hem_cm, False if want_collar else facing, lining, collar_T=T)
            if want_collar:
                nl = sum(pc.get("neck_len", 0.0) for pc in pcs)
                if not all(pc.get("neck_narrowed") for pc in pcs if "torso" in (pc.get("name") or "") or "bodice" in (pc.get("name") or "")):
                    note += " (neckline could not be narrowed for the collar: it is drawn for the wide neckline, check the fit)"
                cp = collar_pieces(nl if nl > 20 else 40.0, collar, seam_cm)
                pcs += cp; note += f" (collar drawn for a {nl:.0f} cm neck opening)"
        slug = re.sub(r"[^A-Za-z0-9]+", "_", garment).strip("_") + "_" + name
        sv = os.path.join(outdir, slug + ".svg")
        placed, W, H = best_layout(pcs, seam_cm, name, sv, paper)
        pdf = os.path.join(outdir, slug + "_" + paper.replace(" ", "") + ".pdf"); n = tile_pdf(sv, pdf, paper=paper)
        dxf = os.path.join(outdir, slug + ".dxf"); write_dxf(placed, dxf)
        aama = os.path.join(outdir, slug + "_AAMA.dxf"); write_astm(pcs, aama, slug, name, seam_cm)
        try: _ok, _msg = check_astm(aama, pcs)
        except Exception as _e: _ok, _msg = False, str(_e)[:80]
        note += " [AAMA file check " + ("OK: " if _ok else "FAILED: ") + _msg + "]"
        for f in (sv, pdf, dxf, aama): zf.write(f, os.path.basename(f))
        all_pcs += pcs; all_sz += [name] * len(pcs)
        info.append(f"{name}: {n} {paper} pages, {len(pcs)} pieces{note}")
        gp = os.path.join(outdir, slug + "_guide.txt"); open(gp, "w").write(guide_text(garment, name, pcs, seam_cm, fabric, meas, hem_cm, facing, lining)); zf.write(gp, os.path.basename(gp))
        if first is None:
            first = os.path.join(outdir, "preview.png")
            cairosvg.svg2png(url=sv, write_to=first, output_width=700, background_color="white")
        shutil.rmtree(wd, ignore_errors=True)
    if len(sizes) > 1 and all_pcs:   # nested sizes: every size in one file, size in the piece name (no grade rules)
        try:
            gname = re.sub(r"[^A-Za-z0-9]+", "_", garment).strip("_")
            nest = os.path.join(outdir, gname + "_ALL_SIZES_nested_AAMA.dxf")
            write_astm(all_pcs, nest, gname, "ALL", seam_cm, size_of=all_sz)
            _ok, _msg = check_astm(nest, all_pcs)
            zf.write(nest, os.path.basename(nest))
            info.append("All sizes in one AAMA file (nested outlines, NOT graded rules): " + ("check OK, " if _ok else "CHECK FAILED: ") + _msg)
        except Exception as _e:
            info.append("Nested multi-size AAMA file skipped: " + str(_e)[:80])
    zf.close()
    return first, zpath, "\n".join(info)
