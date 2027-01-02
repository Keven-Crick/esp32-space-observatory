#!/usr/bin/env python3
"""demo.py [--place LAT,LON] [--seed N] [--fc-mhz MHZ[,MHZ...]] [--stale-hours H] [--shuffle]: finds an imaginary receiver from nothing but Doppler and area codes.
An invented constellation passes over the place, synth.py makes the decodes a small window antenna would collect in 20 hours, and blind_geo.py searches the whole globe.
--fc-mhz       carrier frequency or comma-separated frequencies in MHz (default 1992.5)
--stale-hours  the elements are this old, and the satellites hold their orbit with thrusters while the elements predict decay: solved with and without the drag term
--shuffle      negative control: the area codes are exchanged, there must be no lock
Default: London, 51.51, -0.13. One JSON object; exit code 0 if the result is what it should be. Needs NumPy, about a minute.
The synthetic beams follow the same model as the solver, so this error is optimistic. Real results: docs/POSITIONING.md.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import os
for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"): os.environ.setdefault(_k, "1")
import argparse, json, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blind_geo as B, demo_constellation, orbit, synth

if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("--place", default="51.51,-0.13"); a.add_argument("--seed", type=int, default=11); a.add_argument("--fc-mhz", default="1992.5"); a.add_argument("--stale-hours", type=float, default=0.0); a.add_argument("--shuffle", action="store_true"); A = a.parse_args()
    lat, lon = map(float, A.place.split(",")); freqs = [float(x) for x in A.fc_mhz.split(",") if x.strip()]; t0 = 1893456000.0
    with tempfile.NamedTemporaryFile("w", suffix=".tle") as f:
        f.write(demo_constellation.text(t0)); f.flush(); sats = {d: orbit.Sats(f.name, drag=d) for d in (0.0, 1.0)}
    T = t0 + A.stale_hours * 3600 + np.arange(0, 20 * 3600, 60.0); truth = sats[0.0 if A.stale_hours else 1.0]; o = synth.make(truth, T, lat, lon, A.seed, fc_mhz=freqs[0] if len(freqs) == 1 else freqs); out = dict(place=[lat, lon], fc_mhz=freqs[0] if len(freqs) == 1 else freqs, decodes=len(o["t"]), satellites=len(set(o["sat"].tolist())), elements_age_h=A.stale_hours)
    if A.shuffle: o["tac"] = np.random.default_rng(A.seed).permutation(o["tac"])
    for name, d in (("with_drag_term", 1.0), ("without_drag_term", 0.0)) if A.stale_hours else (("fix", 1.0),):
        q = B.clean(B.estimate(o, sats[d], full=False))["D_tac_anchors"]; out[name] = dict(lat=q["lat"], lon=q["lon"], error_km=round(float(B.gcd(lat, lon, q["lat"], q["lon"])), 1), beam_scatter_km=q["scatter_km"], logL_per_decode=q["logL_per_row"], LOCK=q["LOCK"])
    out["ok"] = bool(out["without_drag_term"]["error_km"] < out["with_drag_term"]["error_km"] if A.stale_hours else not out["fix"]["LOCK"] if A.shuffle else out["fix"]["LOCK"] and out["fix"]["error_km"] < 15); print(json.dumps(out, indent=1)); sys.exit(not out["ok"])
