#!/usr/bin/env python3
"""export_survey.py {towers,passes} [FILE...] [--json] [--url URL]: the cell towers or the satellite passes of this station, as CSV on standard output, or as JSON.

Without a FILE it asks the running observatory, which knows what it has heard since it started and, from the newest part of the log, before that. With files it reads those and needs no server: the log, data/live.jsonl* (the last one to two days), or a saved answer of /api/state.
  python3 scripts/export_survey.py towers > towers.csv
  python3 scripts/export_survey.py passes data/live.jsonl* > passes.csv
The columns, and what is left out because it tells where the antenna is: docs/HEADLESS.md. Look at the file before you publish it.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import argparse, json, pathlib, re, sys, urllib.request
R = pathlib.Path(__file__).resolve().parent.parent; sys.path[:0] = [str(R / "observatory"), str(R / "decoders")]
import survey      # noqa: E402


def order_files(paths):
    """put rotated siblings (live.jsonl.1 before live.jsonl) oldest-first so newer metadata wins and MOST evicts the oldest rows"""
    groups = {}
    for p in paths:
        m = re.fullmatch(r"(.+)\.(\d+)", p)
        base, n = (m[1], int(m[2])) if m else (p, 0)
        groups.setdefault(base, []).append((n, p))
    return [p for items in groups.values() for _, p in sorted(items, key=lambda x: -x[0])]


def records(text):
    """the records of a log, one per line, or of one saved answer of /api/state. None for a line that is damaged"""
    read = lambda t: json.loads(t, parse_constant=lambda _: None)
    try: S = read(text)
    except ValueError: S = None
    if isinstance(S, dict) and "sat_detection" in S:
        for k in ("cell", "cell_sib1", "sat_detection", "sat_dwell"):
            v = S.get(k)
            if isinstance(v, list):
                for r in v: yield r if isinstance(r, dict) else None
            elif v is not None: yield None
        return
    for l in text.splitlines():
        try: r = read(l)
        except ValueError: r = None
        yield r if isinstance(r, dict) else None


def main():
    a = argparse.ArgumentParser(description="The cell towers or the satellite passes of this station as CSV or JSON"); a.add_argument("kind", choices=survey.TABLES); a.add_argument("file", nargs="*", help="data/live.jsonl*, or a saved answer of /api/state. Without one the running observatory is asked")
    a.add_argument("--json", action="store_true"); a.add_argument("--url", default="http://127.0.0.1:8080", help="address of the running observatory; default %(default)s"); A = a.parse_intermixed_args(); form = "json" if A.json else "csv"
    if not A.file:
        try: b = urllib.request.build_opener(urllib.request.ProxyHandler({})).open("%s/api/export/%s.%s" % (A.url.rstrip("/"), A.kind, form), timeout=10).read()
        except (OSError, ValueError) as e: raise SystemExit("no answer from %s: %s. Is observatory/server.py running, in v1.6.3 or newer? Without it, name the log: data/live.jsonl*" % (A.url, getattr(e, "reason", e)))
        sys.stdout.buffer.write(b); return
    S = survey.Survey(); bad = 0; mode = "live"
    for f in order_files(A.file):
        try: text = pathlib.Path(f).read_text(encoding="utf-8", errors="replace")
        except OSError as e: raise SystemExit("%s: %s" % (f, e.strerror))
        try: state = json.loads(text, parse_constant=lambda _: None)
        except ValueError: state = None
        if isinstance(state, dict) and "sat_detection" in state:
            if state.get("mode") in ("demo", "live"): mode = state["mode"]
            if state.get("sat_mhz") is not None:
                try: S.sats.add(survey._finite(state["sat_mhz"]))
                except (TypeError, ValueError): pass
        for r in records(text):
            try: S.add(r)
            except (AttributeError, KeyError, TypeError, ValueError): bad += 1
    if bad: print("%d damaged lines skipped" % bad, file=sys.stderr)
    sys.stdout.buffer.write(survey.dump(A.kind, S.rows(A.kind), form, mode).encode())


if __name__ == "__main__": main()
