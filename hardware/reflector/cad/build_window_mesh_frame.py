"""Window mesh reflector v2, "pipe-socket" frame: fixed 45 mm stand-off, 280 x 400 mm mesh opening, no supports.

Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only. Needs build123d and shapely. Millimetres.

x = across the window, y = up the window, z = into the room. z = 0 is the printed foot face the tape sticks to.
  glass surface            z = -1.0   (1.0 mm tape)
  antenna sticker face     z = -0.5   (about 0.5 mm sticker)
  mesh ledge               z = 44.5   -> 45.0 mm from sticker to mesh

Every joint is a straight chamfered spigot that slides into a socket with 0.30 mm of air on every side.
The spigot has a flat that lies on the print bed, so it needs no support; the socket is slotted there.
Every fastening station is an open 3.4 mm hole with a nut pocket behind it, between two zip-tie slots:
use an M3 screw of any length from 8 to 25 mm, or a zip tie, or both.

    python build_window_mesh_frame.py OUT_DIR      writes stl/, 3mf/ and cad/geometry.json   (--step adds step/)
"""
import json, math, pathlib, sys, zipfile
from build123d import *
from shapely.geometry import LineString, Point, Polygon, box as sbox

# ---------------- parameters -------------------------------------------------
stand = 44.5                        # foot face to mesh ledge
AX, AY = 140.0, 200.0               # half opening: 280 x 400
OX, OY = 158.0, 218.0               # half outside: 316 x 436
B = OX-AX                           # width of the border
foot_w, foot_t = 25.4, 3.2          # the only glass contact, one flat strip per side
web_t, ledge_t, rib_t = 3.6, 5.8, 3.2
fit, seam = 0.30, 0.15              # air per side in every socket; air at every shoulder
lead = 1.5                          # 45 degree lead-in on every spigot nose

# fastening stations
hole_d, nut_af, nut_h = 3.4, 5.75, 2.8
tie_l, tie_w, tie_r = 4.5, 2.2, 0.9
h_off, t_off = 11.4, 12.15          # hole centre and slot centre, offset from the opening (the mesh ends at 9.0)
pitch, pitch_c = 7.0, 5.3           # hole to slot; the corner stations are a little tighter
side_y = (178.0, 112.0, 45.0, -24.0, -60.0, -120.0, -178.0)      # right side; the left side is turned half a turn
top_x = (-80.0, -12.0, 42.0, 94.0)                               # top; -12 also locks the bar joint
corner_x = AX+7.3

# edge-guard strips (room side of the mesh)
trim_t, pocket, pocket_off = 2.8, 0.6, 10.2     # pocket takes a sheet of 298 x 418 with 1.2 mm to spare per side
ridge, ridge_h = (1.2, 2.4), 0.2                # ridge that presses the mesh down next to the opening
strip_gap, slant = 0.30, 3.0
trim_x, trim_y = 68.0, -41.0                    # strip joints, away from the frame joints

# spigots: neck half width, neck height, flare, straight, roof chamfer (all angles 45 degrees)
SMALL = (3.6, 0.8, 1.4, 0.3, 1.4)               # bars: 10 wide, 3.9 high
BIG   = (4.0, 2.4, 4.0, 1.6, 5.0)               # sides: 16 wide, 13 high
bar_v, bar_len = 10.0, 24.0                     # centre (offset from the opening) and length of the bar spigot
corner_len = B-0.3                              # the corner spigots go right through the side
sp_z, sp_len, sp_hole = 12.0, 26.0, 13.0        # side spigot: centre height, length, lock hole
blk_x, blk_z, blk_root, blk_len = AX, 23.5, 10.0, 30.0

rib_y = (91.0, 162.0)                           # C-shaped stiffening ribs, both signs
shade_y, shade_z = 144.0, 9.0                   # tie slots in the side wall for the sun shade, both signs
SH_X, SH_Y, SH_H, SH_T = 55.0, 65.0, 16.0, 2.4  # sun shade
# -----------------------------------------------------------------------------

LEDGE_Z = stand-ledge_t

def bx(x0, x1, y0, y1, z0, z1):
    return Pos((x0+x1)/2, (y0+y1)/2, (z0+z1)/2) * Box(abs(x1-x0), abs(y1-y0), abs(z1-z0))
def face(pts): return make_face(Polyline(*[tuple(p) for p in pts], close=True))
def prism(plane, pts, a, b):
    """outline on a plane, from a to b along its normal"""
    return extrude(plane.offset(a) * face(pts), b-a, dir=tuple(plane.z_dir))
def one(p, name):
    s = p.clean().solids(); assert len(s) == 1, (name, [round(q.volume, 2) for q in s])
    assert s[0].is_valid and s[0].volume > 0, name
    return s[0]

# ---------------- spigot and socket ---------------------------------------------
def section(k, bed_chamfer=0.0):
    """spigot outline: u sideways, v up from the print bed"""
    n, a, f, s, c = k; b = bed_chamfer
    r = [(n-b, 0), (n, b), (n, a), (n+f, a+f), (n+f, a+f+s), (n+f-c, a+f+s+c)]
    return r + [(-u, v) for u, v in reversed(r)]
def height(k): return sum(k[1:])
def half_w(k): return k[0]+k[2]
def grown(k, g): return list(Polygon(section(k)).buffer(g, join_style=2).exterior.coords)[:-1]

def spigot(plane, k, length, root=1.0):
    """plane: origin on the bed at the shoulder, x = sideways, y = up from the bed, z = the way it points"""
    s = prism(plane, section(k, .4), -root, length)
    H, W = height(k), half_w(k); low = min(lead, k[1]+.2)
    wedge = lambda pts: extrude(Plane(origin=plane.origin+plane.x_dir*50, x_dir=plane.z_dir, z_dir=-plane.x_dir) * face(pts), 100, dir=tuple(-plane.x_dir))
    s -= wedge([(length-lead, H), (length+1, H-lead-1), (length+1, H+1), (length-lead, H+1)])
    s -= wedge([(length-low, 0), (length-low, -1), (length+1, -1), (length+1, low+1)])
    side = Plane(origin=plane.origin-plane.y_dir*5, x_dir=plane.z_dir, z_dir=plane.y_dir)     # y of this plane = +-sideways
    for e in (1, -1):
        s -= extrude(side * face([(length-lead, e*W), (length+1, e*(W-lead-1)), (length+1, e*(W+1)), (length-lead, e*(W+1))]), 60, dir=tuple(plane.y_dir))
    return s

def socket(plane, k, depth, mouth=0.8):
    """cutter: the spigot grown by the fit, a slot towards the bed, relief for a squashed first layer, a wide mouth"""
    n = k[0]+fit
    c = prism(plane, grown(k, fit), -1, depth)
    c += prism(plane, [(-n-.4, -1), (n+.4, -1), (n+.4, 0), (n, .4), (-n, .4), (-n-.4, 0)], -1, depth)
    if mouth:
        a = Polygon(grown(k, fit)); steps = 4                # 45 degree mouth in 0.2 mm steps, one per layer
        for i in range(steps):
            g = mouth*(steps-i)/steps
            c += prism(plane, list(a.buffer(g, join_style=2).exterior.coords)[:-1], -1, mouth*(i+1)/steps)
    return c

# ---------------- fastening station ------------------------------------------------
Z = Plane.XY
def hexagon(x, y, af):
    """flats face +-x, so the pocket also prints lying on the side"""
    r = af/math.sqrt(3); return [(x+r*math.cos(math.radians(30+60*i)), y+r*math.sin(math.radians(30+60*i))) for i in range(6)]
def slot(plane, u, v, along_u, along_v, w0, w1, flare=(0, 0), cham=0.5):
    """zip-tie slot with round corners; flare = +-1 at an end that gets a rounded-off mouth"""
    def sk(g): return RectangleRounded(along_u+2*g, along_v+2*g, tie_r+g)
    at = lambda w: plane.offset(w) * Pos(u, v)
    c = extrude(at(w0-1) * sk(0), w1-w0+2, dir=tuple(plane.z_dir))
    if flare[0]: c += loft([at(w0-.1) * sk(cham+.1), at(w0+cham) * sk(0)])
    if flare[1]: c += loft([at(w1-cham) * sk(0), at(w1+.1) * sk(cham+.1)])
    return c
def bore(x, y, z0, z1, roof=False):
    c = Pos(x, y, (z0+z1)/2) * Cylinder(hole_d/2, z1-z0)
    if roof:                                                  # 45 degree roof towards -x, for parts printed on their side
        r = hole_d/2; q = r*math.sqrt(.5); c += prism(Z, [(x-q, y-q), (x-q, y+q), (x-2*q, y)], z0, z1)
    return c
def nut(x, y): return prism(Z, hexagon(x, y, nut_af), LEDGE_Z-1, LEDGE_Z+nut_h)

SIDE = [(AX+h_off, y, "y", pitch) for y in side_y]            # (x, y, direction of the strip, hole to slot)
TOP  = [(x, AY+h_off, "x", pitch) for x in top_x]
CORNER = [(s*corner_x, AY+h_off, "x", pitch_c) for s in (1, -1)]
half_turn = lambda st: [(-x, -y, d, p) for x, y, d, p in st]
ALL = SIDE+TOP+CORNER+half_turn(SIDE+TOP+CORNER)

def slots_of(st):
    x, y, d, p = st
    if d == "y": sx = math.copysign(AX+t_off, x); return [(sx, y+e*p, tie_l, tie_w) for e in (1, -1)]
    sy = math.copysign(AY+t_off, y); return [(x+e*p, sy, tie_w, tie_l) for e in (1, -1)]
def station(st, z0, z1, roof=False, pocket_=True, flare=(1, 0)):
    x, y, d, p = st
    c = bore(x, y, z0-1, z1+1, roof)
    if pocket_: c += nut(x, y)
    for sx, sy, a, b in slots_of(st): c += slot(Z, sx, sy, a, b, z0, z1, flare)
    return c
def notch(st):
    """opens the slots of a spigot to its outer flank, so that no sliver is left"""
    c = Part()
    for sx, sy, a, b in slots_of(st): c += bx(sx-a/2, sx+a/2, AY+t_off, AY+bar_v+half_w(SMALL)+1, LEDGE_Z-1, stand+1)
    return c

# ---------------- sides (right side; printed lying on the outer face) ---------------------
P_SIDE = lambda y: Plane(origin=(OX, y, sp_z), x_dir=(0, 0, -1), z_dir=(0, 1, 0))      # v = -x (up from the bed)
P_CORNER = lambda sy: Plane(origin=(AX, sy*(AY+bar_v), stand), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
def vdown(plane):
    """same plane, but v points to -z (the bars are printed with the mesh face on the bed)"""
    z = plane.z_dir; return Plane(origin=plane.origin, x_dir=Vector(0, 0, -1).cross(z), z_dir=z)

def side_lock():
    """lock of the side joint: 3.4 mm hole, nut pocket on the inside, a tie slot on either side; all along x"""
    pl = Plane(origin=(blk_x, sp_hole, sp_z), x_dir=(0, 1, 0), z_dir=(1, 0, 0))            # u = y, v = z, w = x - blk_x
    c = pl * Cylinder(hole_d/2, 60)
    c += extrude(pl.offset(-1) * face(hexagon(0, 0, nut_af)), nut_h+1, dir=(1, 0, 0))
    for e in (1, -1): c += slot(pl, e*pitch, 0, tie_w, tie_l, 0, OX-blk_x, (1, 1))
    return c

def sides():
    y0, y1 = -OY, OY
    s = bx(OX-web_t, OX, y0, y1, 0, stand) + bx(OX-foot_w, OX, y0, y1, 0, foot_t) + bx(AX, OX, y0, y1, LEDGE_Z, stand)
    s += prism(Plane.XZ, [(OX-web_t, foot_t), (OX-web_t-3, foot_t), (OX-web_t, foot_t+3)], y0, y1)
    xi = OX-web_t+.5
    rib = [(xi, foot_t-.5), (OX-21, foot_t-.5), (OX-21, foot_t), (OX-9.5, foot_t+11.5), (OX-9.5, LEDGE_Z-6), (OX-15.5, LEDGE_Z), (OX-15.5, LEDGE_Z+.5), (xi, LEDGE_Z+.5)]
    for y in rib_y+(OY-rib_t/2,):
        for e in (1, -1): s += prism(Plane.XZ, rib, -(e*y)-rib_t/2, -(e*y)+rib_t/2)
    s += bx(blk_x, OX, -blk_root, blk_len, 0, blk_z)
    # stations, sockets for the bars, slots for the sun shade
    for st in SIDE: s -= station(st, LEDGE_Z, stand, roof=True)
    for sy in (1, -1):
        s -= socket(vdown(P_CORNER(sy)), SMALL, B+1)
        s -= station((corner_x, sy*(AY+h_off), "x", pitch_c), LEDGE_Z, stand, roof=True)
        for e in (1, -1):
            s -= slot(Plane.YZ, sy*shade_y+e*pitch, shade_z, tie_w, tie_l, OX-web_t, OX, (0, 1))
    far = 400
    up = s & bx(0, far, 0, far, -9, 99)
    up = up - socket(P_SIDE(0), BIG, sp_len+.6) - side_lock()
    lo = s & bx(0, far, -far, -seam, -9, 99)
    lo = lo + (spigot(P_SIDE(0), BIG, sp_len) - side_lock())
    return one(up, "side_upper"), one(lo, "side_lower")

# ---------------- top bar (printed with the mesh face on the bed) -----------------------
def bars():
    f = lambda x0, x1: bx(x0, x1, AY, OY, LEDGE_Z, stand)
    mid = vdown(Plane(origin=(0, AY+bar_v, stand), x_dir=(0, 1, 0), z_dir=(-1, 0, 0)))
    lock = (-12.0, AY+h_off, "x", pitch)
    right = f(seam, AX-seam) + spigot(mid, SMALL, bar_len) + spigot(vdown(P_CORNER(1)), SMALL, corner_len)
    pl = Plane(origin=(-AX, AY+bar_v, stand), x_dir=(0, 1, 0), z_dir=(-1, 0, 0))
    left = f(-AX+seam, 0) + spigot(vdown(pl), SMALL, corner_len) - socket(mid, SMALL, bar_len+.6)
    for st in TOP+CORNER:
        c = station(st, LEDGE_Z, stand)
        if st == lock: right -= station(st, LEDGE_Z, stand, flare=(0, 0))+notch(st); left -= c
        elif st in CORNER:
            c = station(st, LEDGE_Z, stand, flare=(0, 0))+notch(st)
            if st[0] > 0: right -= c
            else: left -= c
        elif st[0] > 0: right -= c
        else: left -= c
    return one(right, "bar_right"), one(left, "bar_left")

# ---------------- edge-guard strips (printed with the room side on the bed) ----------------
def trim_parts():
    """plan outline of the whole ring, cut by slanted lines so that no wire end can point into a joint"""
    ringp = sbox(-OX, -OY, OX, OY).difference(sbox(-AX, -AY, AX, AY))
    d = slant; cuts = []
    for sx in (1, -1):
        for sy in (1, -1): cuts.append(LineString([(sx*(AX-1), sy*(AY-d-d/9)), (sx*(OX+1), sy*(AY+d+d/9))]))
    for s in (1, -1):
        cuts.append(LineString([(s*(AX-1), s*(trim_y-d-d/9)), (s*(OX+1), s*(trim_y+d+d/9))]))
        cuts.append(LineString([(s*(trim_x-d-d/9), s*(AY-1)), (s*(trim_x+d+d/9), s*(OY+1))]))
    rest = ringp
    for c in cuts: rest = rest.difference(c.buffer(strip_gap/2, cap_style=2))
    at = lambda x, y: next(p for p in rest.geoms if p.contains(Point(x, y)))
    out = []
    z0, z1 = stand, stand+trim_t; e = 0.6
    for name, (x, y) in dict(top_long=(0, AY+9), top_short=(120, AY+9), side_long=(AX+9, 60), side_short=(AX+9, -120)).items():
        g = at(x, y); pts = list(g.exterior.coords)[:-1]
        small = list(g.buffer(-e, join_style=2).exterior.coords)[:-1]
        t = prism(Z, pts, z0, z1-e) + loft([Pos(0, 0, z1-e) * face(pts), Pos(0, 0, z1) * face(small)], ruled=True)
        t -= bx(-AX-pocket_off, AX+pocket_off, -AY-pocket_off, AY+pocket_off, z0-1, z0+pocket)
        rr = sbox(-AX-ridge[1], -AY-ridge[1], AX+ridge[1], AY+ridge[1]).difference(sbox(-AX-ridge[0], -AY-ridge[0], AX+ridge[0], AY+ridge[0])).intersection(g.buffer(-.01))
        for q in getattr(rr, "geoms", [rr]): t += prism(Z, list(q.exterior.coords)[:-1], z0+pocket-ridge_h, z0+pocket+.2)
        for st in ALL:
            if g.contains(sbox(st[0]-.1, st[1]-.1, st[0]+.1, st[1]+.1)): t -= station(st, z0, z1, pocket_=False, flare=(0, 1))
        out.append(one(t, name))
    return out

# ---------------- sun shade (printed flat) ----------------------------------------------
def shade():
    """white panel between the glass and the board; the board sits behind it on two rails, open at the top and the bottom"""
    X, Y = SH_X/2, SH_Y/2
    s = extrude(RectangleRounded(SH_X, SH_Y, 2), SH_T)
    for e in (1, -1):
        s += bx(e*(X-SH_T), e*X, -Y+2, Y-2, 0, SH_H)
        s += bx(e*4.8, e*7.2, -20, 20, SH_T-.5, SH_T+6)
    s = Part() + s
    pl = Plane.YZ
    for y in (6.0, -6.0): s -= bx(-9, 9, y-tie_l/2, y+tie_l/2, SH_T, SH_T+tie_w)              # tie over the board, under it through the rails
    for y in (pitch, -pitch):
        for e in (1, -1): s -= slot(pl, y, shade_z, tie_w, tie_l, min(e*X, e*(X-SH_T)), max(e*X, e*(X-SH_T)))
    return one(s, "sun_shade")

# ---------------- library ------------------------------------------------------------
NAMES = ["S1_side_upper", "S2_side_lower", "B1_bar_right", "B2_bar_left", "T1_trim_top_long", "T2_trim_top_short", "T3_trim_side_long", "T4_trim_side_short", "sun_shade"]
QTY = {n: 2 for n in NAMES}; QTY["sun_shade"] = 1        # frame parts: once as drawn and once turned half a turn about z

def build():
    """every part in its assembly pose, foot face at z = 0; the shade beside the right side, at the tie slots in its wall"""
    sh = Pos(OX+SH_X/2+.2, shade_y, 0) * shade()
    return dict(zip(NAMES, [*sides(), *bars(), *trim_parts(), sh]))

def print_pose(name, s):
    s = {"S": Plane(origin=(0, 0, 0), x_dir=(0, -1, 0), z_dir=(-1, 0, 0)).location.inverse(), "B": Rot(0, 180, 90), "T": Rot(0, 180, 90), "s": Rot(0, 0, 0)}[name[0]] * s
    if name[:2] in ("T1", "T2") or name[0] == "B": s = Rot(0, 0, 90) * s
    b = s.bounding_box()
    return Pos(-b.center().X, -b.center().Y, -b.min.Z) * s

# plates for a 256 x 256 bed: name, x and y of the part centre, turned half a turn or not. The front left corner stays free.
GAP = 6.2
def layout(size):
    """rows along x, 6 mm or more apart"""
    P1, P2 = [], []
    def row(P, y, names, x0):
        x = x0
        for n, r in names: w, h = size[n]; P.append((n, x+w/2, y+h/2, r)); x += w+GAP
        return y+max(size[n][1] for n, _ in names)+GAP
    y = row(P1, 5.0, [("B1_bar_right", 0)], 40.0)
    for n, r in (("S2_side_lower", 0), ("S2_side_lower", 0), ("S1_side_upper", 0), ("S1_side_upper", 0)): y = row(P1, y, [(n, r)], (256-size[n][0])/2)
    row(P1, y, [("B1_bar_right", 0)], 40.0)
    y = row(P2, 4.0, [("T2_trim_top_short", 0), ("T2_trim_top_short", 0)], 30.0)
    y = row(P2, y, [("T4_trim_side_short", 0)], 40.0); y = row(P2, y, [("T4_trim_side_short", 0)], 40.0)
    for n in ("T3_trim_side_long",)*2+("T1_trim_top_long",)*2: y = row(P2, y, [(n, 0)], (256-size[n][0])/2)
    a = row(P2, y, [("B2_bar_left", 0)], 10.0); row(P2, a, [("B2_bar_left", 0)], 10.0)
    w, h = size["sun_shade"]; P2.append(("sun_shade", 10+size["B2_bar_left"][0]+GAP+h/2, y+w/2, 90))
    return {"Plate_1_Frame": P1, "Plate_2_Edge_Guard_Bars_Shade": P2}

def write_3mf(path, title, items, meshes):
    """plain 3MF: shapes and positions only, no printer or filament profile"""
    res, bld, cfg, n = [], [], [], {}
    for i, (name, x, y, turn) in enumerate(items, 1):
        n[name] = n.get(name, 0)+1; label = f"{name}_{n[name]}"; V, F = meshes[name]
        res.append(f'  <object id="{i}" name="{label}" type="model">\n   <mesh>\n    <vertices>\n' + "\n".join(f'     <vertex x="{a:.5f}" y="{b:.5f}" z="{c:.5f}"/>' for a, b, c in V)
                   + "\n    </vertices>\n    <triangles>\n" + "\n".join(f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in F) + "\n    </triangles>\n   </mesh>\n  </object>")
        c, s = round(math.cos(math.radians(turn))), round(math.sin(math.radians(turn)))
        bld.append(f'  <item objectid="{i}" transform="{c} {s} 0 {-s} {c} 0 0 0 1 {x:.5f} {y:.5f} 0" printable="1"/>')
        cfg.append(f'  <object id="{i}">\n    <metadata key="name" value="{label}"/>\n    <metadata key="extruder" value="1"/>\n    <part id="{i}" subtype="normal_part">\n      <metadata key="name" value="{label}"/>\n    </part>\n  </object>')
    model = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n'
             f' <metadata name="Application">build123d</metadata>\n <metadata name="Title">{title}</metadata>\n <metadata name="Designer">Keven Crick</metadata>\n'
             ' <metadata name="LicenseTerms">GPL-3.0-only</metadata>\n <resources>\n' + "\n".join(res) + "\n </resources>\n <build>\n" + "\n".join(bld) + "\n </build>\n</model>\n")
    files = {"[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n <Default Extension="config" ContentType="application/xml"/>\n</Types>\n',
             "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n</Relationships>\n',
             "3D/3dmodel.model": model, "Metadata/model_settings.config": '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n' + "\n".join(cfg) + "\n</config>\n"}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items(): z.writestr(zipfile.ZipInfo(k, (1980, 1, 1, 0, 0, 0)), v, zipfile.ZIP_DEFLATED)

def read_stl(path):
    """binary STL -> welded vertices and faces"""
    import numpy as np
    b = path.read_bytes(); t = np.frombuffer(b, np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), offset=84)
    V, i = np.unique(np.round(t["v"].reshape(-1, 3).astype(float), 5)+0.0, axis=0, return_inverse=True)
    return V, i.reshape(-1, 3)

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--step"]; out = pathlib.Path(args[0] if args else "..")
    for d in ("stl", "3mf", "cad"): (out/d).mkdir(parents=True, exist_ok=True)
    info, size, meshes = {}, {}, {}
    for n, s in build().items():
        p = print_pose(n, s); b = p.bounding_box().size
        export_stl(p, str(out/"stl"/f"{n}.stl"), tolerance=.002, angular_tolerance=.15)
        if "--step" in sys.argv: (out/"step").mkdir(exist_ok=True); export_step(p, str(out/"step"/f"{n}.step"))
        size[n] = (b.X, b.Y); meshes[n] = read_stl(out/"stl"/f"{n}.stl")
        info[n] = dict(qty=QTY[n], size_mm=[round(v, 2) for v in (b.X, b.Y, b.Z)], solid_cm3=round(p.volume/1000, 3))
        print(f"{n:20s} x{QTY[n]}  {b.X:6.1f} x {b.Y:6.1f} x {b.Z:5.1f}  {p.volume/1000:6.2f} cm3", flush=True)
    for title, items in layout(size).items(): write_3mf(out/"3mf"/f"{title}.3mf", title.replace("_", " "), items, meshes)
    tot = sum(v["solid_cm3"]*v["qty"] for v in info.values())
    print(f"one set: {tot:.1f} cm3 solid = {tot*1.27:.0f} g PETG at 100 % fill")
    (out/"cad"/"geometry.json").write_text(json.dumps(info, indent=1)+"\n")
