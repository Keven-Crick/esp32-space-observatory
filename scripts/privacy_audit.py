#!/usr/bin/env python3
"""privacy_audit.py [DIR] [--words FILE] [--need-words]: fails if anything here could tell where a receiver stands, whose it is, or which private machines it came from.

Every file is read completely: text, source, comments, JSON, HTML, and the readable strings of binary files. Archives (3MF, ZIP) are opened, file names are checked as well.
A file that cannot be read, a link, an unexpected binary or a raw recording without its generator is a failure, not a skip. A .git/config must be free of embedded credentials and tokens.
First it tests itself: one planted leak per rule, and one in a binary, an archive and a file name, must be found, and a clean folder must pass.

Your own secrets (town, coordinates, call signs, host names) do not belong into this file: a list of forbidden words in a public repository would publish them, scrambled or not.
Keep them in a file OUTSIDE the repository and name it with --words or PRIVACY_WORDS. --need-words fails without one. One rule per line:
  word TEXT        any case, not inside a longer word        text TEXT     exactly these characters, anywhere
  item NUMBER      #NUMBER                                   number NUMBER this number, not as part of a longer one
  box LAT LAT LON LON                                        no coordinate in this box: any longitude in it, and a latitude in a line that speaks of places
  regex PATTERN    sample TEXT                               TEXT must be found by the regex above it (self-test)
Exit code 0: no hit. Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import argparse, hashlib, io, os, pathlib, re, sys, tempfile, zipfile
HEX = r"[0-9A-Fa-f]{2}"
# name, pattern, a leak that it must find (written in two pieces, so that this file passes its own check)
GENERIC = [("hardware address", r"(?<![0-9A-Fa-f:])(?:%s:){5}%s(?![0-9A-Fa-f:])" % (HEX, HEX), "02:00:5e" + ":02:00:5e"),
           ("private address", r"(?<![\d.])(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3})(?!(?:\d|\.\d))", "192.168" + ".7.8"),
           ("home folder", r"/(?:home|Users)/[A-Za-z][\w.-]*", "/ho" + "me/someone"), ("ticket number", r"\b(?:PRJ|JIRA|TICKET|BUG|OPS|TASK)-\d{2,}\b", "TASK" + "-1234"), ("internal marking", r"(?i)100 ?% private|\bcompany confidential\b|\binternal only\b", "100% " + "PRIVATE"),
           ("e-mail address", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}", "someone" + "@example.org"), ("serial number in a device path", r"usb-Espressif_\w+?_" + HEX + ":", "usb-Espressif" + "_USB_JTAG_serial_debug_unit_02:"),
           ("key or token", r"-----BEGIN [A-Z ]*PRIVATE KEY|\bgh[pousr]_[A-Za-z0-9]{20}|\bgithub_pat_\w|\bsk-[A-Za-z0-9_-]{20}|\bAKIA[0-9A-Z]{16}|\bxox[abp]-|(?i:(?:token|password|secret|api_key)[\"']?[ \t]*[=:][ \t]*[\"']?[A-Za-z0-9+/_-]{20,})", "tok" + "en=" + "a1B2" * 6),
           ("satellite of a real reception", r"STARLINK-\d{4,}", "STARLINK" + "-12345")]
BINARY = {".bin": "samples", ".stl": "hardware/reflector/stl", ".3mf": "hardware/reflector/3mf", ".png": ("docs", "hardware/reflector/renders"), ".mp4": "docs/media"}
# licence texts stay as they are; random samples and the corners of a 3D model contain every short pattern by chance
ALLOW = [(r"LICENSES/", "e-mail address"), (r"samples/\w+\.bin$", "e-mail address"), (r"hardware/reflector/stl/\w+\.stl$", "e-mail address"), (r"hardware/reflector/3mf/\w+\.3mf!3D/3dmodel\.model$", "own digits")]
# Verified random compressed-mdat false positives bound to exact clip SHA-256 (real metadata/new clips still scanned).
ALLOW_BIN_HITS = {
    ("docs/media/ListenToSpace-launch.mp4", "1166a57012de7e162b2b3e5dfcd50394d525190a84e33c28bb2d2d2a35f207ed"):
    frozenset({("e-mail address", "O@" + "1.Cu"), ("e-mail address", "g@" + "e.Ed")}),
}
NEVER = re.compile(r"(^|/)(\.env|config\.json|private_words[^/]*|station_key|clock\.json|live\.jsonl(\.1)?|__pycache__|[^/]*\.(tle|sqlite3|db|pyc|so|elf|o|ko|pem|key|log))(/|$)")
NUMBER = re.compile(r"(?<![\w.])([-\u2212]?\d{1,3}\.\d+)(?![\w.]*\d)"); PLACE = re.compile(r"(?i)\blat|\blon|north|coordinate|\bsite\b|\bplace\b|\bhome\b|\d\s*°")


def rules(path):
    """-> rules of the word list, boxes, planted leaks"""
    R, boxes, plant = [], [], []
    for l in pathlib.Path(path).read_text().splitlines() if path else ():
        if not l.strip() or l.startswith("#"): continue
        k, v = l.split(" ", 1); v = v.strip()
        if k == "word": R.append(("own word", re.compile(r"(?<![A-Za-z0-9])" + re.escape(v) + r"(?![A-Za-z0-9])", re.I))); plant.append(v)
        elif k == "text": R.append(("own digits" if re.fullmatch(r"[-\d.]+", v) else "own text", re.compile(re.escape(v)))); plant.append(v)
        elif k == "item": R.append(("own item number", re.compile(r"(?<![\w&])#" + re.escape(v) + r"(?![0-9A-Za-z])"))); plant.append("#" + v)
        elif k == "number": R.append(("own number", re.compile(r"(?<![\d.])" + re.escape(v) + r"(?!\d)(?!\.\d)"))); plant.append(v)
        elif k == "regex": R.append(("own pattern", re.compile(v)))
        elif k == "sample": plant.append(v)
        elif k == "box": b = tuple(map(float, v.split())); assert len(b) == 4 and b[0] < b[1] and b[2] < b[3], l; boxes.append(b); plant += ["lat %.3f" % ((b[0] + b[1]) / 2), "x = %.2f" % ((b[2] + b[3]) / 2)]
        else: raise SystemExit("unknown rule: " + k)
    return [(n, re.compile(p)) for n, p, _ in GENERIC] + R, boxes, [s for _, _, s in GENERIC] + plant


def look(name, text, R, boxes):
    out = [(name, text.count("\n", 0, m.start()) + 1, k, m[0]) for k, r in R for m in r.finditer(text)]
    if boxes:
        for n, line in enumerate(text.split("\n"), 1):
            v = [float(q.replace("\u2212", "-")) for q in NUMBER.findall(line)]
            for a, b, c, d in boxes: out += [(name, n, "coordinate", str(q)) for q in v if c <= q <= d or (a <= q <= b and PLACE.search(line))]
    return [h for h in out if not any(re.match(a, h[0]) and h[2] == k for a, k in ALLOW)]


def scan(root, R, boxes):
    root = pathlib.Path(root); H, n = [], 0

    def allow_bin(name, ext):
        where = BINARY.get(ext); where = (where,) if isinstance(where, str) else (where or ())
        return bool(where and any(name.startswith(w + "/") for w in where))

    def data(name, b):
        ext = pathlib.Path(name).suffix.lower()
        if b[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
            if "!" not in name and not allow_bin(name, ext): H.append((name, 0, "unexpected binary file", ext or "no extension"))
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                if z.comment: H.append((name, 0, "archive comment", "?"))
                for i in z.infolist():
                    full = name + "!" + i.filename
                    H.extend((full, 0, "file name: " + h[2], h[3]) for h in look(full, i.filename, R, ()))
                    if NEVER.search(i.filename): H.append((full, 0, "file that must not be published", i.filename))
                    if i.comment: H.append((full, 0, "archive member comment", "?"))
                    data(full, z.read(i))
            return
        try: t = b.decode("utf-8"); text = "\0" not in t
        except UnicodeDecodeError: text = False
        if text:
            if name == ".git/config":
                for ln, line in enumerate(t.splitlines(), 1):
                    if re.match(r"^\s*(?:push)?url\s*=\s*\S*://[^/\s@]+@", line, re.I): H.append((name, ln, "git remote credential", line.strip()))
            H.extend(look(name, t, R, () if name.endswith("3dmodel.model") else boxes)); return      # 3D models are full of numbers
        if not allow_bin(name, ext): H.append((name, 0, "unexpected binary file", ext or "no extension"))
        skip = ALLOW_BIN_HITS.get((name, hashlib.sha256(b).hexdigest()), ()) if any(k[0] == name for k in ALLOW_BIN_HITS) else ()
        for rx, code in ((rb"[\x20-\x7e]{5,}", "ascii"), (rb"(?:[\x20-\x7e]\0){5,}", "utf-16-le")):
            H.extend(h for h in look(name, "\n".join(m.decode(code) for m in re.findall(rx, b)), R, ()) if (h[2], h[3]) not in skip)
        if ext == ".png" and re.search(rb"tEXt|zTXt|iTXt|eXIf", b): H.append((name, 0, "picture with metadata", "text or Exif chunk"))
    for p in sorted(root.rglob("*")):
        name = p.relative_to(root).as_posix()
        if name == ".git" or name.startswith(".git/") and name != ".git/config": continue      # .git as a file: in a worktree it tells where the repository is. Git never takes it along
        if p.is_symlink(): H.append((name, 0, "link", str(p.readlink()))); continue
        if p.is_dir(): continue
        H.extend((name, 0, "file name: " + h[2], h[3]) for h in look(name, name, R, ()))
        if NEVER.search(name): H.append((name, 0, "file that must not be published", name))
        n += 1; data(name, p.read_bytes())
    S = root / "samples"; gen = (S / "make_samples.py").read_text() if (S / "make_samples.py").exists() else ""
    H.extend(("samples/" + q.name, 0, "recording without a generator", q.name) for q in (S.glob("*.bin") if S.is_dir() else ()) if '"%s"' % q.name not in gen)
    return H, n


def self_test(R, boxes, plant):
    bad = []
    with tempfile.TemporaryDirectory() as t:
        d = pathlib.Path(t); (d / ".git").write_text("gitdir: /home/" + "someone/repo/.git/worktrees/x\n"); tree = scan(d, R, boxes)[0]; (d / ".git").unlink(); (d / "docs/media").mkdir(parents=True); (d / "hardware/reflector/3mf").mkdir(parents=True); (d / ".git").mkdir(); (d / "ok.md").write_text("Keven Crick, 51.51, -0.13, #96a0b0, 1992.5 MHz, http://127.0.0.1:8080\n"); clean = scan(d, R, boxes)[0]
        if clean or tree: bad.append("a clean folder does not pass: %s" % (clean or tree))

        def must(what, name, b):
            f = d / name; f.write_bytes(b)
            if not [h for h in scan(d, R, boxes)[0] if h[0].startswith(name)]: bad.append(what)
            f.unlink()
        for w in plant: must(w, "x.md", ("some text\nvalue: %s\n" % w).encode())
        w = plant[0]; z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as o: o.writestr("in/side.txt", "near " + w)
        must("in an archive", "hardware/reflector/3mf/a.3mf", z.getvalue())
        s = next((q for q in plant if re.fullmatch(r"[A-Za-z0-9._-]+", q)), None)
        must("in a picture", "docs/p.png", b"\x89PNG\r\n\x1a\n\xff\0\1" + w.encode() + b"    \0"); must("e-mail in video", "docs/media/clip.mp4", b"\0\0\0\x18ftypmp42\0\xff" + ("someone" + "@example.org").encode() + b"\0"); must("git credential", ".git/config", ("[remote \"origin\"]\n\turl = https://user:pass" + "@example.org/repo.git\n").encode()); must("settings file", ".env", b"LAT=1\n")
        if s: must("in a file name", s + ".md", b"x")
    return len(plant) + 5 + bool(s), bad


def main():
    a = argparse.ArgumentParser(); a.add_argument("dir", nargs="?", default=str(pathlib.Path(__file__).resolve().parent.parent)); a.add_argument("--words", default=os.environ.get("PRIVACY_WORDS")); a.add_argument("--need-words", action="store_true"); A = a.parse_args()
    if A.need_words and not A.words: print("FAIL: no word list"); return 2
    if A.words and pathlib.Path(A.dir).resolve() in pathlib.Path(A.words).resolve().parents: print("FAIL: the word list lies inside the folder that is to be published"); return 2
    R, boxes, plant = rules(A.words); n, bad = self_test(R, boxes, plant)
    if bad: print("SELF-TEST FAILED, not found:", bad); return 2
    H, files = scan(A.dir, R, boxes)
    for h in H: print("%s:%d: %s: %s" % h)
    print("self-test: %d planted leaks found, a clean folder passes; %d generic rules, %s" % (n, len(GENERIC), "%d own rules" % (len(R) - len(GENERIC) + len(boxes)) if A.words else "NO own word list (--words)")); print("%s: %d files, %d hits" % ("FAIL" if H else "PASS", files, len(H))); return int(bool(H))


if __name__ == "__main__": sys.exit(main())
