"""Pictures of the v2 frame. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only. Needs pyvista.

    python render_views.py OUT_DIR
"""
import pathlib, sys
import numpy as np, pyvista as pv
from build123d import *
import build_window_mesh_frame as W, verify_geometry as V

FRAME, FRAME2, TRIM, SHADE, STEEL, NYLON = "#3d6fa5", "#6c9ccd", "#e39a3b", "#f4f4f0", "#8d9298", "#2a2a2a"
def pd(s, tol=.03):
    v, f = s.tessellate(tol, .12); return pv.PolyData(np.array([tuple(p) for p in v]), np.hstack([[3, *t] for t in f])).clean(tolerance=1e-7)
def color(n): return SHADE if n[:3] == "sun" else TRIM if n[0] == "T" else FRAME if n[:2] in ("S1", "B1") else FRAME2
def scene(size=(2400, 1800)):
    p = pv.Plotter(off_screen=True, window_size=size); p.set_background("white"); p.enable_anti_aliasing("ssaa"); return p
def add(p, s, c, op=1.0, edges=True):
    m = pd(s); p.add_mesh(m, color=c, opacity=op, smooth_shading=False, ambient=.28, diffuse=.72, specular=.08)
    if edges: p.add_mesh(m.extract_feature_edges(25, boundary_edges=False, non_manifold_edges=False), color="#1c1c1c", line_width=2.2 if op == 1 else 1)
def shot(p, path, pos, focus, up=(0, 1, 0), zoom=1.0, par=False, fit=False):
    p.camera_position = [pos, focus, up]
    if fit: p.reset_camera()
    if par: p.enable_parallel_projection()
    p.camera.zoom(zoom); p.screenshot(str(path)); p.close(); print(path, flush=True)
def label(p, items, size=34):
    p.add_point_labels(np.array([i[0] for i in items], float), [i[1] for i in items], font_size=size, text_color="black", shape_color="white", shape_opacity=.85, margin=6, point_size=12, point_color="#c02020", always_visible=True)
def sheet(p):
    n = 12/25.4; xs, ys = np.arange(-149, 149.1, 1/n), np.arange(-209, 209.1, 1/n); z = W.stand+.3
    P = [q for x in xs for q in ((x, -209, z), (x, 209, z))]+[q for y in ys for q in ((-149, y, z), (149, y, z))]
    p.add_mesh(pv.PolyData(np.array(P), lines=np.array([[2, 2*i, 2*i+1] for i in range(len(P)//2)]).ravel()), color="#9aa0a6", line_width=1.4)

def main(out):
    out.mkdir(parents=True, exist_ok=True); A = V.assembled(); one = W.build()
    kit = {k: v for k, v in A.items() if k != "sun_shade"}
    # 1 room side: screws on one half, ties on the other
    p = scene((2000, 2400))
    for k, s in A.items(): add(p, s, color(k))
    sheet(p)
    for i, st in enumerate(W.ALL):
        if st[1] > -30: add(p, V.screw(st[0], st[1]), STEEL, edges=False)
        else: add(p, V.tie(st), NYLON, edges=False)
    shot(p, out/"01_assembled_room_side.png", (330, -330, 900), (10, 0, 20), zoom=1.3, fit=True)
    # 2 from below, through the tunnel
    p = scene((2400, 1500))
    for k, s in kit.items(): add(p, s, color(k))
    p.add_mesh(pv.Box((-190, 190, -250, 250, -5, -1)), color="#bfe3ee", opacity=.35); sheet(p)
    shot(p, out/"02_open_tunnel_from_below.png", (50, -760, 60), (0, 0, 22), up=(0, 0, 1), zoom=1.75, fit=True)
    # 3 bar joint: spigot, socket, nut pocket, tie slots; seen from the glass side
    p = scene(); clip = W.bx(-46, 60, 150, 230, 0, 60)
    add(p, Pos(34, 0, 0) * (one["B1_bar_right"] & clip), FRAME); add(p, one["B2_bar_left"] & W.bx(-46, 5, 150, 230, 0, 60), FRAME2)
    add(p, V.nut_solid(-12, W.AY+W.h_off, z0=26), STEEL)
    label(p, [((22, 207, 38.7), "spigot, 45 deg nose"), ((0, 210, 40.8), "socket, 0.30 mm air"), ((-12, 211.4, 28), "M3 nut"), ((-19, 212, 38.7), "tie slot")])
    shot(p, out/"03_bar_joint_open.png", (62, 150, -42), (4, 209, 40), up=(0, .2, -1), zoom=1.45)
    # 4 side joint
    p = scene()
    add(p, Pos(0, -34, 0) * (one["S2_side_lower"] & W.bx(100, 200, -50, 40, -1, 60)), FRAME2); add(p, one["S1_side_upper"] & W.bx(100, 200, -1, 62, -1, 60), FRAME)
    label(p, [((144.9, -18, 12), "spigot"), ((150, 0, 17), "socket"), ((139.9, 13, 12), "nut pocket"), ((139.9, 20, 12), "tie slot"), ((151.4, 45, 38.7), "station")])
    shot(p, out/"04_side_joint_open.png", (20, -120, 85), (147, 4, 20), up=(0, 0, 1), zoom=1.4, fit=True)
    # 5 the same joint closed, cut open along the middle of the spigot
    p = scene()
    for k in ("S1_side_upper", "S2_side_lower"): add(p, one[k] & W.bx(100, 200, -30, 46, -1, W.sp_z), color(k))
    shot(p, out/"05_side_joint_cut.png", (147, 8, 200), (147, 8, 10), zoom=1.45, par=True, fit=True)
    # 6 corner from behind
    p = scene(); clip = W.bx(92, 200, 160, 230, -1, 60)
    add(p, Pos(-26, 0, 0) * (one["B1_bar_right"] & clip), FRAME2); add(p, one["S1_side_upper"] & clip, FRAME)
    shot(p, out/"06_corner_joint_open.png", (20, 110, -70), (138, 203, 32), up=(0, .3, -1), zoom=1.45, fit=True)
    # 7 one station cut open: strip, mesh, ledge, nut, screw
    p = scene(); y = 45.0; cut = W.bx(100, 200, y, y+30, 30, 60)
    for k in ("S1_side_upper", "T3_trim_side_long"): add(p, one[k] & cut, color(k))
    add(p, V.screw(151.4, y, 12) & W.bx(100, 200, y, y+30, 0, 90), STEEL); add(p, V.nut_solid(151.4, y) & cut, "#c9b458")
    add(p, W.bx(139, 149, y, y+30, W.stand, W.stand+.4), "#b0b6bb")
    shot(p, out/"07_station_cut.png", (140, y-60, 50), (148, y+6, 42.5), up=(0, 0, 1), zoom=2.3)
    # 8 sun shade with a small board (21 x 17.8 mm), tied to the side
    p = scene(); add(p, one["sun_shade"], SHADE); add(p, one["S1_side_upper"] & W.bx(100, 200, 95, 200, -1, 60), FRAME)
    c = W.OX+W.SH_X/2+.2; add(p, W.bx(c-8.9, c+8.9, W.shade_y-10.5, W.shade_y+10.5, W.SH_T+6, W.SH_T+7.2), "#1f5a3a"); add(p, W.bx(c-4.5, c+4.5, W.shade_y-13, W.shade_y-6, W.SH_T+7.2, W.SH_T+10.4), STEEL); add(p, W.bx(c-6, c+6, W.shade_y-3, W.shade_y+8, W.SH_T+7.2, W.SH_T+9.4), STEEL)
    shot(p, out/"08_sun_shade.png", (300, 40, 130), (176, 144, 12), up=(0, 0, 1), zoom=1.45, fit=True)
    # 9, 10 plates
    size = {}; pose = {}
    for n, s in one.items(): pose[n] = W.print_pose(n, s); b = pose[n].bounding_box().size; size[n] = (b.X, b.Y)
    for i, (t, items) in enumerate(W.layout(size).items()):
        p = scene((2200, 2000)); p.add_mesh(pv.Box((0, 256, 0, 256, -2, -.05)), color="#dcdcdc"); p.add_mesh(pv.Box((0, 18, 0, 28, -.04, .1)), color="#d86a5c")
        for n, x, y, r in items: add(p, Pos(x, y, 0) * Rot(0, 0, r) * pose[n], color(n))
        shot(p, out/f"{9+i:02d}_plate_{i+1}.png", (128, -60, 330), (128, 122, 0), up=(0, 1, 0), zoom=1.45, fit=True)

if __name__ == "__main__": main(pathlib.Path(sys.argv[1]))
