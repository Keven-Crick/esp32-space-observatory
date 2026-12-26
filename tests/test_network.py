#!/usr/bin/env python3
"""test_network.py: the optional network. Off by default means off: with AGGREGATOR_URL empty no connection is made and no key is created. Then a round trip through a real
collector on a free local port, the rounding of places, and everything the collector must refuse. Exit code 0 only if all holds. Pure standard library.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import copy, http.client, importlib.util, json, pathlib, random, socket, sys, tempfile, threading, time
R = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R / "observatory"))
import federation, server as page, settings
schema = federation.schema
spec = importlib.util.spec_from_file_location("collector_server", R / "collector/server.py"); collector = importlib.util.module_from_spec(spec); spec.loader.exec_module(collector)
bad = []


def check(what, ok): print("PASS" if ok else "FAIL", what); ok or bad.append(what)
def refused(f, *a):
    try: f(*a); return False
    except (schema.Invalid, SystemExit): return True


calls = []; connect = socket.socket.connect; socket.socket.connect = lambda s, a: (calls.append(a), connect(s, a))[1]
try:
    with tempfile.TemporaryDirectory() as d:
        # 1. default: nothing leaves
        def ask(port, method, path, body=None, **h):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10); c.request(method, path, body, h); r = c.getresponse(); b = r.read(); c.close(); return r.status, json.loads(b) if b[:1] in b"{[" else b
        cfg = settings.load({"HTTP_PORT": "0", "DATA_DIR": d}, root=pathlib.Path(d)); check("AGGREGATOR_URL and NETWORK_VIEW_URL are empty by default", cfg["AGGREGATOR_URL"] == cfg["NETWORK_VIEW_URL"] == "" and cfg["SHARE_LOCATION_PRECISION"] == "grid")
        H, stop = page.start(cfg, demo=True, period=.2); time.sleep(3); check("no outgoing connection, no reporter, no key file while it is off", calls == [] and H.app["reporter"] is None and H.app["network"] is None and not (pathlib.Path(d) / "station_key").exists()); threading.Thread(target=H.serve_forever, daemon=True).start(); port = H.server_address[1]
        # 2. the page
        for p in ("/", "/app.js", "/sky3d.js", "/three.min.js", "/styles.css", "/api/state", "/api/sky", "/api/stations", "/api/history?band=2400-2484"): s, b = ask(port, "GET", p); check("GET %s" % p, s == 200 and len(b) > 0)
        s, S = ask(port, "GET", "/api/state"); check("demo state: satellites, bands, cells, receive only", S["mode"] == "demo" and S["rx_only"] and len({r["sib1"]["enb_id"] for r in S["sat_detection"] if r["sib1"]}) == 2 and len(S["bands"]) == 7 and S["cell"] and S["health"]["tx_audit"]["after_boot_blocked"] == 0)
        s, K = ask(port, "GET", "/api/sky"); check("demo sky: heard satellites are above the horizon", sum(c["heard"] is not None and c["heard"]["tier"] == "decoded" for c in K["up"]) == 2)
        check("a foreign host name is refused", ask(port, "GET", "/api/state", Host="evil.example")[0] == 421 and ask(port, "GET", "/api/state", Host="a@127.0.0.1")[0] == 421 and ask(port, "GET", "/api/state", Host="127.0.0.1.evil.example")[0] == 421 and ask(port, "GET", "/api/state", Host="localhost.evil.example")[0] == 421); J = {"Content-Type": "application/json"}
        check("order: listen to a band", ask(port, "POST", "/api/rx/focus", '{"band":"2320-2345"}', **J)[0] == 200 and ask(port, "GET", "/api/state")[1]["focus"] == "2320-2345")
        check("order with charset parameter accepted, NaN rejected", ask(port, "POST", "/api/rx/focus", '{"band":"auto"}', **{"Content-Type": "application/json; charset=utf-8"})[0] == 200 and ask(port, "POST", "/api/rx/focus", '{"band":NaN}', **J)[0] == 400)
        check("orders outside the list are refused", [ask(port, "POST", p, b, **J)[0] for p, b in (("/api/rx/focus", '{"band":"915"}'), ("/api/tx/send", "{}"), ("/api/rx/pause", '{"paused":1}'))] == [400, 404, 404])
        check("orders from another web page are refused", ask(port, "POST", "/api/rx/focus", '{"band":"auto"}', Origin="http://evil.example", **J)[0] == 403 and ask(port, "POST", "/api/rx/focus", '{"band":"auto"}')[0] == 403)
        stop.set(); H.shutdown(); H.server_close()
        # 2b. settings validation & follow() rotation
        envp = pathlib.Path(d) / ".env"; envp.write_text('STATION_NAME="A # B"\n', encoding="utf-8")
        check("quoted # in .env preserved and invalid settings refused", settings.load({"DATA_DIR": d}, root=pathlib.Path(d))["STATION_NAME"] == "A # B" and all(refused(settings.load, e, pathlib.Path(d)) for e in ({"MAX_DIE_C": "nan"}, {"ANTENNA": "2"}, {"HTTP_PORT": "99999"}, {"ALT_KM": "101"})))
        envp.unlink()
        adir = pathlib.Path(d) / "addons"; adir.mkdir(); fp = adir / "a.jsonl"; fp.write_text('{"ts_utc":"2030-01-01T00:00:00Z","title":"first","freq_mhz":100.0}\n', encoding="utf-8")
        seen_a = []; st_f = threading.Event()
        class _Sink:
            add = staticmethod(seen_a.append)
        tf = threading.Thread(target=page.follow, args=(_Sink(), dict(DATA_DIR=d, ADDONS="a"), st_f), daemon=True); tf.start()
        for _ in range(40):
            if seen_a: break
            time.sleep(.1)
        fp.rename(adir / "a.jsonl.1"); fp.write_text('{"ts_utc":"2030-01-01T00:00:01Z","title":"second","freq_mhz":101.0}\n', encoding="utf-8")
        for _ in range(40):
            if len(seen_a) >= 2: break
            time.sleep(.1)
        st_f.set(); tf.join(3); check("addon follow survives log rotation", [r["title"] for r in seen_a] == ["first", "second"])
        # 3. places
        g = random.Random(1); far = 0
        for _ in range(20000): a, o = g.uniform(-90, 90), g.uniform(-180, 180); x, y = schema.to_grid(a, o, "grid"); far = max(far, abs(x - a), abs(y - o)); assert schema.to_grid(x, y, "grid") == [x, y]
        check("grid: every place becomes the centre of its 0.5 degree cell", far <= .2501 and schema.to_grid(51.5074, -0.1278, "grid") == [51.75, -0.25] == schema.to_grid(51.99, -0.49, "grid")); check("coarse and none", schema.to_grid(51.5074, -0.1278, "coarse") == [52.5, -2.5] and schema.to_grid(51.5, -0.1, "none") is None); check("poles and date line", schema.to_grid(90, 180, "grid") == [89.75, 179.75] and schema.to_grid(-90, -180, "coarse") == [-87.5, -177.5])
        # 4. what is in a report
        rows = [json.loads(l) for l in (R / "samples/demo_feed.jsonl").read_text().splitlines()]; cfg.update(LAT=51.507412, LON=-0.127812, STATION_NAME="Test station"); key = "0" * 31 + "1"; rep = federation.summary(cfg, rows, 1893456123, key); t = json.dumps(rep)
        check("report: valid, rounded, satellites counted", rep["station"]["grid"] == [51.75, -0.25] and rep["satellites"]["sib1"] > 0 and rep["satellites"]["names"] and rep["period"]["from"] == "2030-01-01T00:00Z"); check("report: no exact place, Doppler, area code, cell number, frame, delay, raw message or port", not any(w in t for w in ("51.507", "0.1278", "doppler", "tac", "cell_id", "frame", "delay", "raw", "hex", "port", "pci")))
        cfg["SHARE_LOCATION_PRECISION"] = "none"; r0 = federation.summary(cfg, rows, 0 + 1893456000, key); check("precision none: no place and no satellite names", r0["station"]["grid"] is None and "names" not in r0["satellites"]); cfg["SHARE_LOCATION_PRECISION"] = "grid"
        check("a token over plain http, and 0, 0 as a place, are refused", refused(federation.base, "http://collector.example", "x") and refused(federation.Reporter, dict(cfg, AGGREGATOR_URL="https://c.example", LAT=0.0, LON=0.0), threading.Event()))
        # 5. round trip
        C = collector.serve(port=0, db=d + "/c.sqlite3", token="secret", rate=1000); threading.Thread(target=C.serve_forever, daemon=True).start(); port = C.server_address[1]; url = "http://127.0.0.1:%d" % port; stop = threading.Event()
        cfg.update(AGGREGATOR_URL=url, AGGREGATOR_TOKEN="secret"); rp = federation.Reporter(cfg, stop, period=3600); [rp.add(r) for r in rows]; rp.send(1893456123); stop.set(); L = ask(port, "GET", "/api/v1/stations")[1]["stations"]; check("ingest, then stations", rp.status == "reported" and len(L) == 1 and [L[0]["lat"], L[0]["lon"]] == [51.75, -0.25] and L[0]["name"] == "Test station" and L[0]["latest"]["satellites"]["sib1"] > 0)
        check("the station key is not shown", rp.key not in json.dumps(ask(port, "GET", "/api/v1/feed")[1]) + json.dumps(L)); check("the page reads the collector", federation.stations(url)[0]["name"] == "Test station")
        auth = {"Authorization": "Bearer secret"}; post = lambda b, **h: ask(port, "POST", "/api/v1/ingest", b, **{**auth, **h})[0]; n0 = len(ask(port, "GET", "/api/v1/feed")[1]["reports"]); check("the same period twice counts once", post(json.dumps(dict(rep, station=dict(rep["station"], key=rp.key)))) == 202 and len(ask(port, "GET", "/api/v1/feed")[1]["reports"]) == n0)
        # 6. refusals
        check("no token, wrong token", post(t, Authorization="") == 401 and post(t, Authorization="Bearer secre") == 401); check("too large", post(b" " * (schema.MAX_BYTES + 1)) == 413 and post(b"{}", **{"Content-Length": "999999999999"}) == 413); check("not JSON, deep nesting, wrong encoding", [post(b) for b in (b"{", b"[" * 9000, b"\xff\xfe{}")] == [400] * 3)

        def mut(f): r = copy.deepcopy(rep); f(r); return json.dumps(r)
        M = {"exact coordinates": lambda r: r["station"].update(grid=[51.5074, -0.1278]), "a Doppler field": lambda r: r["satellites"].update(doppler_hz=100), "an unknown field": lambda r: r.update(ssid="x"), "a number that is text": lambda r: r["satellites"].update(sib1="1"), "true as a number": lambda r: r["satellites"].update(sib1=True), "NaN": lambda r: r["satellites"].update(best_sigma=float("nan")), "infinity": lambda r: r["satellites"].update(best_sigma=float("inf")), "a huge number": lambda r: r["satellites"].update(best_sigma=10 ** 400), "HTML in the name": lambda r: r["station"].update(name="<img src=x>"), "an exact time": lambda r: r["period"].update({"from": "2030-01-01T00:03:27Z"}), "invalid calendar date": lambda r: r["period"].update({"from": "2030-02-31T00:00Z"}), "boolean minutes": lambda r: r["period"].update(minutes=True), "duplicate bands": lambda r: r["bands"].append(copy.deepcopy(r["bands"][0])), "Unicode digits in key": lambda r: r["station"].update(key="\u0660" * 32), "names with a coarse place": lambda r: r["station"].update(precision="coarse", grid=[52.5, -2.5]), "a transmitting station": lambda r: r.update(rx_only=False), "a list instead of a report": None}
        for k, f in M.items(): check("refused: " + k, post(mut(f) if f else "[]") == 422)
        check("wrong path, wrong limit", ask(port, "GET", "/etc/passwd")[0] == 404 and ask(port, "GET", "/api/v1/feed?limit=9999")[0] == 400); check("still healthy, and nothing of all that was stored", ask(port, "GET", "/api/v1/health")[1]["ok"] and len(ask(port, "GET", "/api/v1/feed")[1]["reports"]) == n0)
        # duplicate Content-Length and key_hash collision -> 400 / 403
        raw_s = socket.create_connection(("127.0.0.1", port), timeout=5); raw_s.sendall(b"POST /api/v1/ingest HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer secret\r\nContent-Length: 2\r\nContent-Length: 2\r\n\r\n{}"); dup_cl = raw_s.recv(64); raw_s.close()
        check("duplicate Content-Length refused", b"400" in dup_cl)
        C.store.db.execute("UPDATE stations SET key_hash=? WHERE id=?", ("0" * 64, L[0]["id"])); C.store.db.commit()
        check("mismatched full key_hash refused with 403", post(json.dumps(dict(rep, station=dict(rep["station"], key=rp.key)))) == 403)
        C.rate = collector.Rate(2, cap=3); [C.rate.ok("10.0.0.%d" % i) for i in range(6)]; check("rate table bounded by LRU cap", len(C.rate.b) <= 3); check("rate limit", [post(t) for _ in range(3)][-1] == 429)
        # 7. bounded
        s = collector.Store(":memory:", days=1, most=50, stations=20); full = 0
        for i in range(200):
            q = copy.deepcopy(rep); q["station"]["key"] = "%032x" % (i % 30); q["period"]["from"] = "2030-01-0%dT%02d:%d0Z" % (1 + i // 144, i // 6 % 24, i % 6)
            try: s.add(q, now=1000.0 + 61 * i)
            except OverflowError: full += 1
        check("the store stays within its limits", s.db.execute("SELECT COUNT(*) FROM reports").fetchone()[0] <= 51 and len(s.list()) <= 20 and full > 0)
        s.swept = 0; s.sweep(1e6); check("old reports and stations are forgotten", s.list() == [] and s.feed(10) == []); s.db.close()
        C.shutdown(); C.server_close(); C.store.db.close()
finally:
    socket.socket.connect = connect
print("PASS" if not bad else "%d FAILED: %s" % (len(bad), bad)); sys.exit(bool(bad))
