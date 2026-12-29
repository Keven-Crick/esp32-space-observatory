"""Checks the files in stl/ and 3mf/ and the assembled v2 frame, and writes geometry_report.json. No printer is contacted.

Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only. Needs build123d, shapely, numpy, scipy.

    python verify_geometry.py [FOLDER]             FOLDER holds stl/, 3mf/ and cad/ (default: the folder above this file)

Every "clear" check has a control: a slightly larger probe has to hit plastic, otherwise the check fails.
"""
import json, math, pathlib, sys, zipfile, xml.etree.ElementTree as ET
import numpy as np
from build123d import *
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from shapely.geometry import MultiPoint, box as sbox
import build_window_mesh_frame as W

R, EPS = {}, 1e-4
def check(name, ok, value):
    R[name] = {"ok": bool(ok), "value": value}; print("PASS" if ok else "FAIL", name, json.dumps(value), flush=True)

# ---------------- helpers ------------------------------------------------------------
def bb(s): b = s.bounding_box(); return (b.min.X, b.min.Y, b.min.Z, b.max.X, b.max.Y, b.max.Z)
def hit(a, b):
    """common volume in mm3"""
    p, q = bb(a), bb(b)
    if any(p[i] >= q[i+3]-1e-6 or q[i] >= p[i+3]-1e-6 for i in range(3)): return 0.0
    c = a & b
    if c is None: return 0.0
    return sum(s.volume for s in c.solids()) if hasattr(c, "solids") else sum(s.volume for x in c for s in x.solids())
def hits(parts, probe): return sum(hit(p, probe) for p in parts.values())

def assembled(shade=True):
    out = {}
    for n, s in W.build().items():
        if n == "sun_shade":
            if shade: out[n] = s
            continue
        out[n+"_1"] = s; out[n+"_2"] = Rot(0, 0, 180) * s
    return out

# hardware, also used by render_views.py
def screw(x, y, length=12, top=W.stand+W.trim_t): return Pos(x, y, top-length/2) * Cylinder(1.5, length) + Pos(x, y, top+.85) * Cylinder(2.85, 1.7)
def nut_solid(x, y, af=5.5, z0=W.LEDGE_Z+W.nut_h-2.4, h=2.4): return W.prism(W.Z, W.hexagon(x, y, af), z0, z0+h) - Pos(x, y, z0+h/2) * Cylinder(1.5, h+1)
def tie(st, w=3.6, t=1.2):
    """a closed zip tie through both slots of a station"""
    a, b = W.slots_of(st); lo, hi = W.LEDGE_Z, W.stand+W.trim_t; out = Part()
    al, up = (w, t) if st[2] == "y" else (t, w)
    for x, y, _, _ in (a, b): out += W.bx(x-al/2, x+al/2, y-up/2, y+up/2, lo-t, hi+t)
    x0, x1 = sorted((a[0], b[0])); y0, y1 = sorted((a[1], b[1]))
    for z in (lo-t, hi): out += W.bx(x0-al/2, x1+al/2, y0-up/2, y1+up/2, z, z+t)
    return out

def stl_facts(path):
    V, F = W.read_stl(path); P = V[F]
    e = np.sort(np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    _, inv, cnt = np.unique(e, axis=0, return_inverse=True, return_counts=True); inv = inv.ravel()
    d = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]); same_way = len(np.unique(d, axis=0)) == len(d)
    vol = float(np.einsum("ij,ij->i", P[:, 0], np.cross(P[:, 1], P[:, 2])).sum()/6)
    n = np.cross(P[:, 1]-P[:, 0], P[:, 2]-P[:, 0]); area = np.linalg.norm(n, axis=1)/2; nz = n[:, 2]/np.maximum(2*area, 1e-12)
    # faces over air that are flatter than 45 degrees, joined into patches; the short side is the bridge
    tri = np.tile(np.arange(len(F)), 3); order = np.argsort(inv, kind="stable"); pair = tri[order].reshape(-1, 2) if (cnt == 2).all() else np.zeros((0, 2), int)
    body = connected_components(coo_matrix((np.ones(len(pair)), pair.T), (len(F),)*2), directed=False)[0]
    air = (nz < -math.cos(math.radians(44))) & (P[:, :, 2].min(1) > .01) & (area > 1e-6)
    k = pair[air[pair].all(1)]; _, lab = connected_components(coo_matrix((np.ones(len(k)), k.T), (len(F),)*2), directed=False)
    span = 0.0
    for l in np.unique(lab[air]):
        r = MultiPoint(P[(lab == l) & air].reshape(-1, 3)[:, :2]).minimum_rotated_rectangle
        if r.geom_type != "Polygon": continue
        c = list(r.exterior.coords); span = max(span, min(math.dist(c[0], c[1]), math.dist(c[1], c[2])))
    size = V.max(0)-V.min(0)
    return dict(open_edges=int((cnt == 1).sum()), non_manifold_edges=int((cnt > 2).sum()), bodies=int(body), consistent=bool(same_way),
                cm3=round(vol/1000, 3), size_mm=[round(float(x), 2) for x in size], z_min=round(float(V[:, 2].min()), 4), widest_bridge_mm=round(span, 2))

def holes(s, r=W.hole_d/2):
    """axes of all round bores of this radius along z"""
    out = set()
    for f in s.faces():
        if f.geom_type != GeomType.CYLINDER or abs(f.radius-r) >= 1e-6: continue
        a = f.axis_of_rotation
        if abs(a.direction.Z) > .999: out.add((round(a.position.X, 5), round(a.position.Y, 5)))
    return out

def main(root):
    solids = W.build(); info = json.loads((root/"cad"/"geometry.json").read_text())
    # ---- files
    for n in W.NAMES:
        f = stl_facts(root/"stl"/f"{n}.stl"); want = solids[n].volume/1000
        check("stl "+n, f["open_edges"] == f["non_manifold_edges"] == 0 and f["bodies"] == 1 and f["consistent"] and f["cm3"] > 0 and abs(f["cm3"]/want-1) < .002
              and f["z_min"] == 0 and f["size_mm"] == info[n]["size_mm"] and f["widest_bridge_mm"] <= 9, f)
    check("no other files in stl/", {p.stem for p in (root/"stl").iterdir()} == set(W.NAMES), len(W.NAMES))
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}; count = {}
    for p in sorted((root/"3mf").glob("*.3mf")):
        z = zipfile.ZipFile(p); bad = z.testzip(); r = ET.fromstring(z.read("3D/3dmodel.model")); hull, zs, same = [], [], True
        obj = {o.get("id"): o for o in r.iterfind(".//m:object", ns)}
        for i in r.iterfind(".//m:item", ns):
            o = obj[i.get("objectid")]; name = o.get("name").rsplit("_", 1)[0]; count[name] = count.get(name, 0)+1
            V = np.array([[float(v.get(k)) for k in "xyz"] for v in o.iterfind(".//m:vertex", ns)])
            F = np.array([[int(t.get(k)) for k in ("v1", "v2", "v3")] for t in o.iterfind(".//m:triangle", ns)])
            v, f = W.read_stl(root/"stl"/f"{name}.stl"); same &= V.shape == v.shape and np.abs(V-v).max() < 1e-4 and (F == f).all()
            T = np.array([float(x) for x in i.get("transform").split()]).reshape(4, 3); V = V @ T[:3]+T[3]
            hull.append(MultiPoint(V[:, :2]).convex_hull); zs += [V[:, 2].min(), V[:, 2].max()]
        ext = [min(h.bounds[0] for h in hull), min(h.bounds[1] for h in hull), max(h.bounds[2] for h in hull), max(h.bounds[3] for h in hull)]
        gap = min(a.distance(b) for i, a in enumerate(hull) for b in hull[:i]); corner = min(h.distance(sbox(0, 0, 18, 28)) for h in hull)
        check("plate "+p.stem, bad is None and same and ext[0] > 0 and ext[1] > 0 and ext[2] < 256 and ext[3] < 256 and gap >= 6 and corner > 0 and abs(min(zs[::2])) < 1e-6 and max(zs[::2]) < 1e-6,
              dict(parts=len(hull), smallest_gap_mm=round(gap, 2), bed_extent_mm=[round(x, 1) for x in ext], front_left_keep_clear_mm=round(corner, 2), z_min=round(min(zs), 4), tallest_mm=round(max(zs), 2), same_shapes_as_stl=bool(same)))
    check("the plates hold one full set, on two plates", count == W.QTY and len(list((root/"3mf").glob("*.3mf"))) == 2, count)

    # ---- assembled frame
    A = assembled(); frame = {k: v for k, v in A.items() if k[0] in "SB"}; trim = {k: v for k, v in A.items() if k[0] == "T"}; kit = {**frame, **trim}
    lo = [min(bb(s)[i] for s in kit.values()) for i in range(3)]; hi = [max(bb(s)[i+3] for s in kit.values()) for i in range(3)]
    check("outside 316 x 436 mm, foot at 0", [round(hi[i]-lo[i], 3) for i in (0, 1)] == [2*W.OX, 2*W.OY] and abs(lo[2]) < 1e-6, dict(width=round(hi[0]-lo[0], 3), height=round(hi[1]-lo[1], 3), foot_z=round(lo[2], 4), room_side_z=round(hi[2], 3)))
    ledge = {round(bb(s)[5], 4) for s in frame.values()}
    check("stand-off: 44.5 mm printed, 45.0 mm from sticker to mesh", ledge == {44.5}, dict(ledge_z=sorted(ledge), sticker_to_mesh=44.5+1.0-0.5))
    n = 0; worst = 0; keys = list(A)
    for i, a in enumerate(keys):
        for b in keys[:i]: n += 1; worst = max(worst, hit(A[a], A[b]))
    ctl = hit(A["S1_side_upper_1"], Pos(0, 0, .5) * A["B1_bar_right_1"])
    check("no two assembled parts overlap", worst < EPS and ctl > 1, dict(parts=len(A), pairs=n, worst_mm3=round(worst, 5), control_mm3=round(ctl, 1)))

    # ---- sockets: how far can the spigot move before it touches, and does it slide in
    tidy = lambda keep, s: s & keep
    J = {"side joint": ("S2_side_lower_1", "S1_side_upper_1", W.bx(100, 200, 1, 23, -9, 99), (0, 1, 0), (0, 0, 1), (1, 0, 0), W.sp_len),
         "bar joint": ("B1_bar_right_1", "B2_bar_left_1", W.bx(-21, -1, 150, 230, 0, 99), (-1, 0, 0), (0, 1, 0), (0, 0, 1), W.bar_len),
         "corner, right": ("B1_bar_right_1", "S1_side_upper_1", W.bx(141, 155.5, 150, 230, 0, 99), (1, 0, 0), (0, 1, 0), (0, 0, 1), W.corner_len),
         "corner, left": ("B2_bar_left_1", "S2_side_lower_2", W.bx(-155.5, -141, 150, 230, 0, 99), (-1, 0, 0), (0, 1, 0), (0, 0, 1), W.corner_len)}
    for name, (m, f, keep, d, s1, s2, L) in J.items():
        core = tidy(keep, A[m]); air = {}
        for lab, v, e in (("sideways", s1, 1), ("sideways, other way", s1, -1), ("up from the bed / down", s2, 1), ("other way", s2, -1)):
            a, b = 0.0, 1.0
            for _ in range(12):
                t = (a+b)/2
                if hit(Pos(*(e*t*q for q in v)) * core, A[f]) > 1e-3: b = t
                else: a = t
            air[lab] = round((a+b)/2, 3)
        # the slot side is open for the flat of the spigot; there the flanks stop it at fit * sqrt(2)
        walls = core.distance_to(A[f]); slide = max(hit(Pos(*(-t*q for q in d)) * A[m], A[f]) for t in np.linspace(0, L+2, 15))
        check(f"{name}: 0.30 mm of air all round, slides in by hand", abs(walls-W.fit) < .005 and all(W.fit-.005 <= x <= W.fit*math.sqrt(2)+.01 for x in air.values()) and slide < EPS,
              dict(nearest_wall_mm=round(walls, 3), free_play_mm=air, engagement_mm=L, lead_in_mm=W.lead, overlap_while_sliding_mm3=round(slide, 5)))

    # ---- fastening stations
    H = lambda P: set().union(*[holes(s) for s in P.values()]); hf, ht = H(frame), H(trim); want = [(x, y) for x, y, _, _ in W.ALL]
    off = lambda S, p: min(math.dist(p, q) for q in S)
    dev = max(max(off(hf, p), off(ht, p)) for p in want)
    check("3.4 mm holes of strips and frame are concentric", len(hf) == len(ht) == len(want) == 26 and dev < 1e-3, dict(stations=len(want), worst_offset_mm=round(dev, 5)))
    rod = lambda r, z0, z1: [Pos(x, y, (z0+z1)/2) * Cylinder(r, z1-z0) for x, y in want]
    clear = [hits(kit, p) for p in rod(W.hole_d/2-.005, 20, 60)]; tight = [hits(kit, p) for p in rod(W.hole_d/2+.05, 20, 60)]
    stack = W.trim_t+W.ledge_t-W.nut_h
    check("every hole is open all the way: M3 x 8 to M3 x 25", max(clear) < EPS and min(tight) > .5, dict(probe_mm=3.39, free_depth_below_the_strip_mm=round(W.stand+W.trim_t-20, 1), worst_mm3=round(max(clear), 5), control_mm3=round(min(tight), 2), clamped_plastic_mm=round(stack, 2), thread_of_M3x8_in_nut_mm=round(8-stack, 2)))
    hx = lambda af, z0, z1: [W.prism(W.Z, W.hexagon(x, y, af), z0, z1) for x, y in want]
    clear = [hits(kit, p) for p in hx(W.nut_af-.01, W.LEDGE_Z-5, W.LEDGE_Z+W.nut_h-.005)]; tight = [hits(kit, p) for p in hx(W.nut_af+.1, W.LEDGE_Z, W.LEDGE_Z+W.nut_h-.005)]; deep = [hits(kit, p) for p in hx(W.nut_af-.01, W.LEDGE_Z, W.LEDGE_Z+W.nut_h+.1)]
    check("nut pockets 5.75 x 2.8 mm, reachable from behind", max(clear) < EPS and min(tight) > .2 and min(deep) > .2, dict(count=len(clear), worst_mm3=round(max(clear), 5), control_wider_mm3=round(min(tight), 2), control_deeper_mm3=round(min(deep), 2)))
    sl = lambda g, z0, z1: [extrude(Pos(x, y, z0) * RectangleRounded(a+2*g, b+2*g, W.tie_r), z1-z0, dir=(0, 0, 1)) for st in W.ALL for x, y, a, b in W.slots_of(st)]
    clear = [hits(kit, p) for p in sl(-.005, 36, 50)]; tight = [hits(kit, p) for p in sl(.05, 36, 50)]
    loops = max(hits(kit, tie(st)) for st in W.ALL)
    check("zip-tie slots 4.5 x 2.2 mm, two at every station, a 3.6 mm tie goes round", max(clear) < EPS and min(tight) > .2 and loops < EPS, dict(slots=len(clear), worst_mm3=round(max(clear), 5), control_mm3=round(min(tight), 2), closed_tie_mm3=round(loops, 5)))
    # lock of the side joints, along x
    pl = Plane(origin=(0, W.sp_hole, W.sp_z), x_dir=(0, 1, 0), z_dir=(1, 0, 0)); two = {k: A[k] for k in ("S1_side_upper_1", "S2_side_lower_1")}
    r1, r2 = (hits(two, pl.offset(150) * Cylinder(r, 60)) for r in (W.hole_d/2-.005, W.hole_d/2+.05))
    n1, n2 = (hits(two, extrude(pl.offset(W.blk_x-5) * W.face(W.hexagon(0, 0, af)), W.nut_h+5-.005, dir=(1, 0, 0))) for af in (W.nut_af-.01, W.nut_af+.1))
    t1, t2 = (max(hits(two, extrude(pl.offset(130) * Pos(e*W.pitch, 0) * RectangleRounded(W.tie_w+2*g, W.tie_l+2*g, W.tie_r), 40, dir=(1, 0, 0))) for e in (1, -1)) for g in (-.005, .05))
    check("side joint lock: hole, nut pocket and two tie slots go through both parts", max(r1, n1, t1) < EPS and min(r2, n2, t2) > .2, dict(clear_mm3=[round(x, 5) for x in (r1, n1, t1)], control_mm3=[round(x, 2) for x in (r2, n2, t2)], plastic_between_head_and_nut_mm=round(OXB-W.nut_h, 1)))

    # ---- window side
    feet = [s & W.bx(-300, 300, -300, 300, 0, .01) for s in frame.values()]; feet = [q for f in feet if f is not None for q in f.solids()]
    xr = sorted({(round(bb(f)[0], 2), round(bb(f)[3], 2)) for f in feet}); area = sum(f.volume for f in feet)/.01/100
    check("only the two side feet touch the glass, 25.4 mm wide, flat", xr == [(-158.0, -132.6), (132.6, 158.0)], dict(x_ranges=xr, contact_cm2=round(area, 1)))
    w, h = W.OX-W.foot_w, W.LEDGE_Z; t1 = hits(kit, W.bx(-w+.01, w-.01, -300, 300, -1, h-.01)); t2 = hits(kit, W.bx(-w+.01, w-.01, -300, 300, -1, h+.1))
    check("open tunnel, top and bottom", 2*w >= 255 and h >= 38 and t1 < EPS and t2 > 1, dict(clear_width=round(2*w, 1), clear_height=round(h, 1), inside_mm3=round(t1, 5)))
    o1, o2, o3 = (hits(kit, W.bx(-x, x, -y, y, W.foot_t+12, 60)) for x, y in ((140-.001, 200-.001), (140.1, 200-.001), (140-.001, 200.1)))
    check("280 x 400 mesh opening is clear, and exactly that size", o1 < EPS and min(o2, o3) > 1, dict(only_the_feet_reach_further_in_mm=round(W.AX-(W.OX-W.foot_w), 1), inside_mm3=round(o1, 5), control_mm3=[round(o2, 1), round(o3, 1)]))

    # ---- mesh sheet and edge guard
    sheet = lambda g, t: W.bx(-149-g, 149+g, -209-g, 209+g, W.stand+.001, W.stand+t)
    m1, m2 = hits(kit, sheet(1.19, W.pocket-W.ridge_h-.001)), hits(kit, sheet(1.3, W.pocket-W.ridge_h-.001)); rods = sum(hit(sheet(.6, .6), p) for p in rod(1.5, 40, 50))
    check("298 x 418 sheet lies flat inside the strips and clear of every screw", m1 < EPS and m2 > 1 and rods < EPS, dict(spare_per_side_mm=1.2, worst_mm3=round(m1, 5), control_mm3=round(m2, 1), screw_overlap_mm3=round(rods, 5)))
    # a thin slice of the strips just above the ledge: every line outwards from the sheet edge has to end in plastic
    from shapely.geometry import LineString, Polygon
    from shapely.ops import unary_union
    lip = []
    for s in trim.values():
        for q in section(s, section_by=Plane.XY.offset(W.stand+.3)).faces(): lip.append(Polygon([tuple(v)[:2] for v in q.outer_wire().discretize()] if hasattr(q.outer_wire(), "discretize") else [tuple(q.outer_wire().position_at(i/2000))[:2] for i in range(2000)]).buffer(0))
    lip = unary_union(lip); wires = [(LineString([(e*149, y), (e*165, y)])) for e in (1, -1) for y in np.arange(-209, 209.01, .1)]+[LineString([(x, e*209), (x, e*225)]) for e in (1, -1) for x in np.arange(-149, 149.01, .1)]
    thin = min(lip.intersection(w).length for w in wires)
    check("a plastic lip closes off the wire ends on all four edges", thin >= 2.5, dict(lines_tested=len(wires), thinnest_lip_mm=round(thin, 2), strip_gap_mm=W.strip_gap))

    # ---- sun shade
    s1 = A["sun_shade"]; ties = 0
    for e in (1, -1):
        y = W.shade_y+e*W.pitch; ties += hits(A, W.bx(150, W.OX+4, y-.6, y+.6, W.shade_z-1.8, W.shade_z+1.8))
    ctl = hits(A, W.bx(150, W.OX+4, W.shade_y-.6, W.shade_y+.6, W.shade_z-1.8, W.shade_z+1.8))
    air_y = hit(s1, W.bx(W.OX+3, W.OX+20, 0, 218, W.SH_T+.01, 30))
    check("sun shade: its tie slots line up with the slots in the side; open at the top and the bottom", ties < EPS and ctl > 1 and air_y < EPS, dict(tie_mm3=round(ties, 5), control_mm3=round(ctl, 1), chimney_mm3=round(air_y, 5), size_mm=info["sun_shade"]["size_mm"]))

    path = root/"cad"/"geometry_report.json"
    if path.exists():                                                    # slicer results are added by hand, keep them
        R.update({k: v for k, v in json.loads(path.read_text()).items() if k.startswith("slicer")})
    path.write_text(json.dumps(R, indent=1)+"\n")
    bad = [k for k, v in R.items() if not v["ok"]]; print(f"{len(R)-len(bad)} of {len(R)} checks pass"); return 1 if bad else 0

OXB = W.OX-W.blk_x
if __name__ == "__main__":
    sys.exit(main(pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent))
