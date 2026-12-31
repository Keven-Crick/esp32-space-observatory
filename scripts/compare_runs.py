#!/usr/bin/env python3
"""compare_runs.py: reproducible before/after A/B experiment comparison for ESP32 Space Observatory logs.

Compare two sets of logs (--before / --after), two UTC windows inside one log, or a single log split by
midpoint (--split auto), relative duration (--split 6h), or ISO-8601 UTC timestamp (--split 2026-12-31T02:00Z).
Without files, asks the running observatory at --url.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import argparse, json, pathlib, sys, urllib.error, urllib.parse, urllib.request
R = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R / "observatory"), str(R / "decoders")]
import compare  # noqa: E402


def _fetch(url, form, split_spec, label_a, label_b):
    qs = urllib.parse.urlencode({"split": split_spec, "label_a": label_a, "label_b": label_b})
    target = "%s/api/export/compare.%s?%s" % (url.rstrip("/"), form, qs)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        return opener.open(target, timeout=15).read()
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            body = json.loads(e.read().decode("utf-8", errors="replace"))
            if isinstance(body, dict) and body.get("error"):
                detail = ": " + str(body["error"])
        except ValueError:
            pass
        raise SystemExit("server at %s returned HTTP %d%s" % (url, e.code, detail))
    except (OSError, ValueError) as e:
        raise SystemExit("no answer from %s: %s. Is observatory/server.py running? Without it, name the log: data/live.jsonl*" % (url, getattr(e, "reason", e)))


def main(argv=None):
    a = argparse.ArgumentParser(description="Reproducible before/after A/B experiment comparison for ESP32 Space Observatory logs")
    a.add_argument("file", nargs="*", help="data/live.jsonl* (used with --split or --before-window/--after-window; omit to query --url)")
    a.add_argument("--before", nargs="+", metavar="FILE", help="log files for run A (Before)")
    a.add_argument("--after", nargs="+", metavar="FILE", help="log files for run B (After)")
    a.add_argument("--split", metavar="SPEC", help="split single log by 'auto', duration (e.g. 6h), or ISO-8601 UTC timestamp")
    a.add_argument("--before-window", metavar="START..END", help="optional ISO UTC range for run A")
    a.add_argument("--after-window", metavar="START..END", help="optional ISO UTC range for run B")
    a.add_argument("--label-a", default="Before", help="label for run A (default: Before)")
    a.add_argument("--label-b", default="After", help="label for run B (default: After)")
    a.add_argument("--url", default="http://127.0.0.1:8080", help="running observatory URL when no files are passed")
    g = a.add_mutually_exclusive_group()
    g.add_argument("--json", action="store_true", help="output privacy-safe JSON")
    g.add_argument("--csv", action="store_true", help="output privacy-safe CSV")
    g.add_argument("--md", action="store_true", help="output Markdown table")
    A = a.parse_intermixed_args(argv)

    try:
        la = compare.clean_label(A.label_a, "Before")
        lb = compare.clean_label(A.label_b, "After")
    except ValueError as e:
        a.error(str(e))

    if bool(A.before) != bool(A.after):
        a.error("pass both --before and --after together")
    if A.before and A.split:
        a.error("use either --before/--after or --split, not both")

    try:
        if A.before:
            report = compare.compare_two_sets(A.before, A.after, before_window=A.before_window, after_window=A.after_window, label_a=la, label_b=lb)
        elif A.before_window or A.after_window:
            if not (A.before_window and A.after_window and A.file):
                a.error("--before-window and --after-window without --before/--after require both windows and log FILEs")
            report = compare.compare_two_sets(A.file, A.file, before_window=A.before_window, after_window=A.after_window, label_a=la, label_b=lb)
        elif A.file:
            report = compare.compare_split(A.file, split=A.split or "auto", label_a=la, label_b=lb)
        else:
            spec = A.split or "auto"
            compare.parse_split_spec(spec)
            if A.csv:
                sys.stdout.buffer.write(_fetch(A.url, "csv", spec, la, lb))
                return 0
            raw = _fetch(A.url, "json", spec, la, lb)
            if A.json:
                sys.stdout.buffer.write(raw)
                return 0
            report = json.loads(raw.decode("utf-8"))
            sys.stdout.buffer.write((compare.render_markdown(report) if A.md else compare.render_text(report)).encode("utf-8"))
            return 0
    except ValueError as e:
        a.error(str(e))
    except OSError as e:
        raise SystemExit("%s: %s" % (e.filename or "log", e.strerror or e))

    bad = report["stats"]["damaged_lines_a"] + report["stats"]["damaged_lines_b"]
    if bad:
        print("%d damaged lines skipped" % bad, file=sys.stderr)
    out = compare.dump_json(report) if A.json else compare.dump_csv(report) if A.csv else compare.render_markdown(report) if A.md else compare.render_text(report)
    sys.stdout.buffer.write(out.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
