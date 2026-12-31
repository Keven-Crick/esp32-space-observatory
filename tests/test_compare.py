#!/usr/bin/env python3
"""Tests and negative controls for observatory/compare.py, scripts/compare_runs.py, and /api/export/compare.*."""
import csv, datetime, http.client, io, json, pathlib, subprocess, sys, tempfile, threading
R = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R / "observatory"), str(R / "decoders")]
import compare, server, settings  # noqa: E402

fail = 0


def check(name, ok):
    global fail
    print("PASS" if ok else "FAIL", name)
    fail += not ok


def utc(t):
    return datetime.datetime.fromtimestamp(t, datetime.UTC).strftime("%Y-%m-%dT%H:%M:%S.123456Z")


def synth_run(t0, n_dwells=30, step_s=180.0, hit_mod=3, snr_offset=0.0, mib_base=22.0, fc=1992.5, die_temp=42.0, clipped=0, cal="4g-tower", inject_canary=False, cells=tuple((1960.0 + k, 150 + 3 * k, 88888 + k) for k in range(6)), tech="LTE"):
    """cells: (MHz, cell number, site number or None if no SIB1 was decoded)"""
    recs = []
    for i in range(n_dwells):
        t = t0 + i * step_s
        hit = (i % hit_mod == 0)
        recs.append(dict(type="health", ts_utc=utc(t), state="receiving", die_temp_c=die_temp, port="/dev/ttyACM9_CANARY" if inject_canary else "/dev/ttyACM0", clock_ppm=3.4567 if inject_canary else 1.2, cal_source=cal))
        recs.append(dict(type="sat_dwell", ts_utc=utc(t + 1), dwell=i + 1, fc_mhz=fc, mode="locked 40 ms", cells=1 if hit else 0, span_s=2.0))
        if hit:
            r = dict(
                type="sat_detection", ts_utc=utc(t + 2), dwell=i + 1, fc_mhz=fc, pci=211 + (i % 3),
                mib_sigma=mib_base + (i % 5) * 0.5, clock_ppm=3.4567 if inject_canary else 1.2, cal_source=cal,
                doppler_hz=-14231.5, delay_us=421.7, frame_number=777,
                sib1=dict(plmns=["310-830"], enb_id=90007) if i % 2 == 0 else None,
                match=dict(name="DEMO-SAT-1", norad=99001, tier="moving"),
            )
            if inject_canary:
                r["lat"], r["lon"] = 51.51, -0.13
            recs.append(r)
        for k, (mhz, pci, site) in enumerate(cells):
            snr = 12.0 + k + snr_offset + (i % 3) * 0.1
            recs.append(dict(type="cell", tech=tech, ts_utc=utc(t + 5 + k), band="B2", fc_mhz=mhz, pci=pci, snr_db=snr, tier="MIB", bw_mhz=10))
            if i == 0 and site is not None:
                recs.append(dict(type="cell_sib1", ts_utc=utc(t + 6 + k), fc_mhz=mhz, pci=pci, plmns=["310-260"], tac=42424, cell_id_hex="0xdeadbeef", enb_id=site))
        recs.append(dict(type="cell", tech="LTE", ts_utc=utc(t + 15), band="B2", fc_mhz=1976.0, pci=150, snr_db=2.0 + snr_offset, tier="sync", bw_mhz=10))
        recs.append(dict(type="cell", tech="LTE", ts_utc=utc(t + 16), band="B2", fc_mhz=fc, pci=211, snr_db=10.0, tier="MIB", bw_mhz=5))
        recs.append(dict(type="band", band="2320-2345", ts_utc=utc(t + 20), floor_db=40.0 - 0.5 * snr_offset, external_excess_db=6.0 + snr_offset, clipped=clipped, carriers=[dict(from_mhz=2320, to_mhz=2324, excess_db=5.0 + snr_offset, service="SXM")]))
        recs.append(dict(type="ble", ts_utc=utc(t + 25), channel=37, listen_ms=100, sync=50, crc_ok=30 + int(snr_offset * 2)))
    return recs


def write_jsonl(path, recs, extra_bad=()):
    with open(path, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")
        for line in extra_bad:
            f.write(line + "\n")


def main():
    w = compare.wilson_ci(15, 30)
    check("Wilson 95% CI symmetric around 0.5", abs(w[0] + w[1] - 1.0) < 1e-9 and 0.30 < w[0] < 0.35)
    g0, g10, g600 = compare.poisson_count_ci(0), compare.poisson_count_ci(10), compare.poisson_count_ci(600)
    check("Exact Garwood Poisson 95% CI matches reference bounds", g0[0] == 0.0 and abs(g0[1] - 3.688879) < 1e-4 and abs(g10[0] - 4.7954) < 0.01 and abs(g10[1] - 18.3904) < 0.01 and 550 < g600[0] < 600 < g600[1] < 655)
    p_same = compare.two_prop_pvalue(15, 30, 15, 30)
    p_diff = compare.two_prop_pvalue(3, 30, 24, 30)
    p_big = compare.two_prop_pvalue(500, 1500, 750, 1500)
    check("Fisher exact and large-N pooled-z p-values behave properly", p_same == 1.0 and p_diff < 1e-6 and p_big < 1e-6)

    with tempfile.TemporaryDirectory() as td:
        D = pathlib.Path(td)
        t0 = 1767225600.0
        a_recs = synth_run(t0, n_dwells=30, hit_mod=3, snr_offset=0.0, mib_base=20.0, inject_canary=True)
        b_recs = synth_run(t0 + 10000, n_dwells=30, hit_mod=1, snr_offset=3.5, mib_base=29.0, inject_canary=True)
        fa, fb = D / "a.jsonl", D / "b.jsonl"
        write_jsonl(fa, a_recs, extra_bad=('{"broken": ', '{"type":"sat_dwell","ts_utc":"2026-01-01T00:00:00Z","cells":NaN}'))
        write_jsonl(fb, b_recs)

        rep = compare.compare_two_sets([fa], [fb], label_a="=SUM(1,1)", label_b="Dipole")
        rep2 = compare.compare_two_sets([fa], [fb], label_a="=SUM(1,1)", label_b="Dipole")
        rev = compare.compare_two_sets([fb], [fa], label_a="Dipole", label_b="Sticker")
        check("Strong B improvement returns 'B better (terrestrial only)' with positive paired tower SNR & hit-rate CIs",
              rep["verdict"] == "B better (terrestrial only)" and (rep["towers"]["n_paired"], rep["towers"]["n_masts"], rep["towers"]["sign_test_p"]) == (6, 6, 0.0312)
              and abs(rep["towers"]["delta_db"] - 3.5) < 0.05 and rep["towers"]["ci95_db"][0] > 3.0
              and rep["satellites"]["hit_rate"]["ci95"][0] > 0.4 and rep["stats"]["damaged_lines_a"] == 2)
        check("Reverse order returns 'A better (terrestrial only)'", rev["verdict"] == "A better (terrestrial only)" and rev["towers"]["delta_db"] < -3.0)
        check("Deterministic byte-identical JSON, CSV, text, and Markdown outputs",
              compare.dump_json(rep) == compare.dump_json(rep2)
              and compare.dump_csv(rep) == compare.dump_csv(rep2)
              and compare.render_text(rep) == compare.render_text(rep2)
              and compare.render_markdown(rep) == compare.render_markdown(rep2))

        jtxt, ctxt, ttxt, mtxt = compare.dump_json(rep), compare.dump_csv(rep), compare.render_text(rep), compare.render_markdown(rep)
        blob = jtxt + ctxt + ttxt + mtxt
        forbidden_vals = ("51.51", "-0.13", "3.4567", "ttyACM9_CANARY", "0xdeadbeef", "42424", "88888", "-14231.5", "421.7", "DEMO-SAT-1")
        forbidden_keys = {"lat", "lon", "clock_ppm", "port", "pci", "cell_id_hex", "tac", "enb_id", "doppler_hz", "delay_us", "frame_number"}
        seen_keys = set()
        def walk(x):
            if isinstance(x, dict):
                seen_keys.update(x.keys())
                for v in x.values(): walk(v)
            elif isinstance(x, list):
                for v in x: walk(v)
        walk(json.loads(jtxt))
        rows = list(csv.reader(io.StringIO(ctxt)))
        check("Privacy & CSV formula-injection negative controls (zero sensitive values/keys, leading '=' escaped)",
              all(v not in blob for v in forbidden_vals)
              and seen_keys.isdisjoint(forbidden_keys)
              and rows[1][2] == "'=SUM(1,1)"
              and all(s.endswith("0Z") for s in rep["runs"]["a"]["span_utc"]))

        same = compare.compare_two_sets([fa], [fa])
        check("Identical A == B control returns 'No clear difference'", same["verdict"] == "No clear difference" and same["towers"]["delta_db"] == 0.0)
        # One good pass: 41 looks an hour on each side, nothing in A, the last 12 looks of B in a row, no tower. The interval excludes zero, because it takes the 12 looks for 12 independent ones
        one_pass = lambda t, last: [dict(type="sat_dwell", ts_utc=utc(t + 90.0 * i), dwell=i + 1, fc_mhz=1992.5, mode="locked 40 ms", cells=int(i >= 41 - last), span_s=2.0) for i in range(41)]
        f_none, f_pass = D / "none.jsonl", D / "pass.jsonl"
        write_jsonl(f_none, one_pass(t0, 0)); write_jsonl(f_pass, one_pass(t0 + 10000, 12))
        cluster = compare.compare_two_sets([f_none], [f_pass]); mirror = compare.compare_two_sets([f_pass], [f_none]); hr = cluster["satellites"]["hit_rate"]
        check("One cluster of satellite hits names no winner, either way round, and is still reported",
              cluster["verdict"] == mirror["verdict"] == "No clear difference" and "satellite hit rate +29.3 pp" in cluster["verdict_reason"] and "satellite hit rate -29.3 pp" in mirror["verdict_reason"]
              and (hr["hits_a"], hr["dwells_a"], hr["hits_b"], hr["dwells_b"]) == (0, 41, 12, 41) and hr["ci95"][0] > 0.1 and not cluster["warnings"])
        check("Every export says that looks of one pass are not independent",
              all("looks within one pass are not" in t for t in (compare.dump_json(cluster), compare.dump_csv(cluster), compare.render_text(cluster), compare.render_markdown(cluster))))
        f_mix = D / "mix.jsonl"
        write_jsonl(f_mix, synth_run(t0 + 10000, n_dwells=30, hit_mod=30, snr_offset=3.5, mib_base=20.0))
        mix = compare.compare_two_sets([fa], [f_mix], label_b="Setup B")
        check("A verdict is about terrestrial signals only, and says so also when satellites went the other way",
              mix["verdict"] == "B better (terrestrial only)" and mix["satellites"]["verdict"] == "inconclusive" and mix["satellites"]["hit_rate"]["ci95"][1] < 0
              and mix["verdict_reason"].startswith("Setup B improved reception of shared terrestrial reference signals by 3.5 dB (95% CI 3.5 to 3.5 dB, 6 masts). Satellite reception remains inconclusive")
              and "satellite hit rate -30.0 pp" in mix["verdict_reason"])

        # What counts as one mast. 3.5 dB better on every cell in all of these
        def gain(cells, tech="LTE"):
            write_jsonl(D / "m0.jsonl", synth_run(t0, cells=cells, tech=tech)); write_jsonl(D / "m1.jsonl", synth_run(t0 + 10000, cells=cells, tech=tech, snr_offset=3.5))
            r = compare.compare_two_sets([D / "m0.jsonl"], [D / "m1.jsonl"]); return r["towers"]["n_paired"], r["towers"]["n_masts"], r["towers"]["sign_test_p"], r["verdict"][:8]
        far = [(1960.0 + k, 150 + 3 * k, 88888 + k) for k in range(6)]; mute = lambda cells: [(f, p, None) for f, p, _ in cells]
        check("Eight cells of one site are one observation, and five masts in the same direction are too few",
              gain([(1960.0 + k, 150 + k, 4242) for k in range(8)]) == (8, 1, 1.0, "No clear") and gain(far[:5]) == (5, 5, 0.0625, "No clear") and gain(far) == (6, 6, 0.0312, "B better"))
        check("Without site numbers: a group of three cell numbers is one mast, on one carrier or on several",
              gain(mute([(1960.0, 150, 0), (2140.0, 150, 0), (740.0, 152, 0)]))[:2] == (3, 1) and gain(mute([(1960.0, 150, 0), (1960.0, 151, 0), (1960.0, 152, 0), (1960.0, 153, 0)]))[:2] == (4, 2) and gain(mute(far))[:2] == (6, 6))
        check("Two site numbers are two masts whatever the cell numbers. A cell without one joins one of them, and never makes them one",
              gain([(1960.0, 150, 1), (2140.0, 150, 2)])[:2] == (2, 2) and gain([(1960.0, 150, 1), (2140.0, 150, 2), (740.0, 150, None)])[:2] == (3, 2) and gain([(1960.0, 150, 1), (2140.0, 151, None), (740.0, 152, None)])[:2] == (3, 1))
        write_jsonl(D / "n0.jsonl", synth_run(t0) + synth_run(t0, cells=mute(far[:3]), tech="5G NR")); write_jsonl(D / "n1.jsonl", synth_run(t0 + 10000, snr_offset=3.5) + synth_run(t0 + 10000, cells=mute(far[:3]), tech="5G NR", snr_offset=-9.0))
        both = compare.compare_two_sets([D / "n0.jsonl"], [D / "n1.jsonl"])["towers"]
        check("4G and 5G are not counted together: they can hang on one mast", (both["tech"], both["n_paired"], both["n_masts"], both["delta_db"]) == ("LTE", 6, 6, 3.5))

        # The same carrier and cell number in both runs, but another site in the SIB1 of the second one: another mast, for example after a move
        def across(sites_b, ops_b=("310-260",)):
            """six cells, all 4 dB better in B. sites_b: their site numbers there, 5000 to 5005 in A"""
            run = lambda t, sites, **k: synth_run(t, cells=[(1960.0 + i, 150 + 3 * i, n) for i, n in enumerate(sites)], **k)
            write_jsonl(D / "s0.jsonl", run(t0, range(5000, 5006))); write_jsonl(D / "s1.jsonl", [{**r, "plmns": list(ops_b)} if r["type"] == "cell_sib1" else r for r in run(t0 + 10000, sites_b, snr_offset=4.0)])
            r = compare.compare_two_sets([D / "s0.jsonl"], [D / "s1.jsonl"]); w = [x for x in r["warnings"] if "not the same mast" in x]
            return (r["towers"]["n_paired"], r["towers"]["n_masts"], r["towers"]["sign_test_p"], r["towers"]["ci95_db"], r["verdict"][:8]), [x.split()[0] for x in w]
        same = [5000, 5001, 5002, 5003, 5004, 5005]
        check("A cell with another site number in the second run is no pair: five true pairs name no winner, and six other masts are none",
              across(same) == ((6, 6, 0.0312, [4.0, 4.0], "B better"), []) and across(same[:5] + [6005]) == ((5, 5, 0.0625, None, "No clear"), ["1"]) and across([6000 + i for i in range(6)]) == ((0, 0, None, None, "No clear"), ["6"]))
        check("Nor is one of another operator with the same site number. A cell that only one run decoded stays a pair",
              across(same, ("310-410",)) == ((0, 0, None, None, "No clear"), ["6"]) and across(same, ("310-410", "310-260"))[0][:2] == (6, 6) and across(same[:5] + [None])[0][:2] == (6, 6))

        f_tiny = D / "tiny.jsonl"
        write_jsonl(f_tiny, synth_run(t0, n_dwells=6, step_s=30.0))
        tiny = compare.compare_split([f_tiny], split="auto")
        check("Small-sample control returns 'Too little data yet' with warning",
              tiny["verdict"] == "Too little data yet" and any("Small sample" in w for w in tiny["warnings"]))

        f_conf = D / "conf.jsonl"
        write_jsonl(f_conf, synth_run(t0 + 10000, n_dwells=25, fc=2112.5, die_temp=54.0, clipped=1, cal="uncalibrated"))
        conf = compare.compare_two_sets([fa], [f_conf])
        wtxt = "\n".join(conf["warnings"])
        check("Confound controls fire on sat-freq, +12 C temp, calibration, and clipping spike",
              "Satellite frequencies changed" in wtxt and "Die temperature shifted" in wtxt and "Crystal calibration" in wtxt and "Clipped sweeps" in wtxt)

        write_jsonl(D / "live.jsonl.1", a_recs)
        write_jsonl(D / "live.jsonl", b_recs)
        sp_iso = compare.compare_split([D / "live.jsonl", D / "live.jsonl.1"], split=utc(t0 + 8000))
        sp_dur = compare.compare_split([D / "live.jsonl", D / "live.jsonl.1"], split="2h")
        check("Rotated log ordering + ISO and relative-duration splits produce 'B better (terrestrial only)'",
              sp_iso["verdict"] == "B better (terrestrial only)" and sp_dur["verdict"] == "B better (terrestrial only)")

        cfg = settings.load({"DATA_DIR": str(D), "HTTP_HOST": "127.0.0.1", "HTTP_PORT": 0, "ALLOW_WEB_ORIGIN": "https://listentospace.com"}, root=D)
        H, stop = server.start(cfg, demo=True)
        port = H.server_address[1]
        threading.Thread(target=H.serve_forever, daemon=True).start()
        try:
            def req(path, hdrs=None, method="GET"):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                c.request(method, path, headers=hdrs or {})
                r = c.getresponse(); body = r.read(); h = dict(r.getheaders()); c.close()
                return r.status, h, body
            s1, h1, b1 = req("/api/export/compare.json?split=auto&label_a=One&label_b=Two")
            s2, h2, b2 = req("/api/export/compare.csv?split=3m&label_a=%3DSUM(1,1)")
            s3, _, _ = req("/api/export/compare.json?split=bogus")
            s4, _, _ = req("/api/export/compare.json?split=auto&extra=1")
            s5, _, _ = req("/api/export/compare.json", {"Host": "evil.example"})
            s6, h6, _ = req("/api/export/compare.json", {"Origin": "https://listentospace.com"})
            s7, _, _ = req("/api/export/compare.json", {"Origin": "https://listentospace.com", "Access-Control-Request-Method": "GET"}, method="OPTIONS")
            check("Demo HTTP /api/export/compare.{json,csv} return 200 attachment + valid deterministic output",
                  s1 == 200 and "attachment" in h1.get("Content-Disposition", "") and json.loads(b1)["verdict"] == "Too little data yet"
                  and s2 == 200 and b"'=SUM(1,1)" in b2)
            check("HTTP input validation (400/421) and ALLOW_WEB_ORIGIN guest CORS refusal",
                  s3 == 400 and s4 == 400 and s5 == 421 and s6 == 200 and "Access-Control-Allow-Origin" not in h6 and s7 == 403)
            cli_url = subprocess.check_output([sys.executable, "-B", str(R / "scripts/compare_runs.py"), "--split", "auto", "--url", "http://127.0.0.1:%d" % port], text=True)
            check("CLI --url fetches running observatory cleanly", "Verdict: Too little data yet" in cli_url)
        finally:
            stop.set(); H.shutdown(); H.server_close()

        cfg_l = settings.load({"DATA_DIR": str(D), "HTTP_HOST": "127.0.0.1", "HTTP_PORT": 0}, root=D)
        Hl, stopl = server.start(cfg_l, demo=False)
        portl = Hl.server_address[1]
        threading.Thread(target=Hl.serve_forever, daemon=True).start()
        try:
            c = http.client.HTTPConnection("127.0.0.1", portl, timeout=5)
            c.request("GET", "/api/export/compare.json?split=2h")
            r = c.getresponse(); bl = json.loads(r.read()); c.close()
            check("HTTP live mode reads DATA_DIR/live.jsonl* and returns 'B better (terrestrial only)'", r.status == 200 and bl["verdict"] == "B better (terrestrial only)")
        finally:
            stopl.set(); Hl.shutdown(); Hl.server_close()

        cli_demo = subprocess.check_output([sys.executable, "-B", str(R / "scripts/compare_runs.py"), "--split", "auto", str(R / "samples/demo_feed.jsonl")], text=True)
        check("Real CLI dry-run on samples/demo_feed.jsonl succeeds", "Experiment Comparison:" in cli_demo and "Verdict: Too little data yet" in cli_demo)

    print("\nALL COMPARE CHECKS PASS" if not fail else "\n%d COMPARE CHECKS FAILED" % fail)
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
