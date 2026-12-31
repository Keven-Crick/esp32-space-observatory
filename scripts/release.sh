#!/bin/sh
# release.sh vX.Y.Z NOTES [FILE...] [--dry-run]: publish what is on main as an annotated tag and a GitHub release, after every check.
# NOTES: the text of the release, Markdown. FILE: a download to attach, for example the firmware. --dry-run: all checks, then only print the commands. A published tag never moves.
# Needs git, gh (signed in) and what test_repo.sh needs. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
set -eu
die() { echo "release.sh: $*" >&2; exit 1; }
run() { for a do case $a in *[!A-Za-z0-9_./:@=+-]*) a="'$a'" ;; esac; printf '%s ' "$a"; done; echo; [ -n "$dry" ] || "$@"; }

dry=; for a do shift; if [ "$a" = --dry-run ]; then dry=1; else set -- "$@" "$a"; fi; done
[ $# -ge 2 ] || die "usage: scripts/release.sh vX.Y.Z NOTES [FILE...] [--dry-run]"
TAG=$1; shift
nl='
'
case $TAG in *"$nl"*) die "not a version like v1.2.3: $TAG" ;; esac
printf '%s\n' "$TAG" | grep -qxE 'v(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}' || die "not a version like v1.2.3: $TAG"
for f do shift; [ -f "$f" ] && [ -s "$f" ] || die "missing or empty: $f"; case $f in /*) ;; *) f=$PWD/$f ;; esac; set -- "$@" "$f"; done
NOTES=$1; shift
cd "$(dirname "$0")/.."
[ -s README.md ] || die "README.md is missing or empty"
[ -n "$dry" ] || gh auth status > /dev/null || die "gh is missing or not signed in"

[ -z "$(git status --porcelain)" ] || die "the working tree is not clean, see git status"
head=$(git rev-parse HEAD); remote=$(git ls-remote origin refs/heads/main "refs/tags/$TAG") || die "origin does not answer"
case $remote in *"refs/tags/$TAG"*) die "$TAG is already on origin" ;; esac
if git rev-parse -q --verify "refs/tags/$TAG" > /dev/null; then die "$TAG already exists here"; fi
[ "$(printf '%s\n' "$remote" | cut -f1)" = "$head" ] || die "HEAD is not main on origin: push, or pull, first"
grep -qF "\"esp32-space-observatory/${TAG#v} (" decoders/spacecraft.py || die "AGENT in decoders/spacecraft.py does not say ${TAG#v}"

sha256sum --quiet --strict -c SHA256SUMS && [ "$(cut -c67- SHA256SUMS)" = "$(git ls-files | grep -vx SHA256SUMS | LC_ALL=C sort)" ] || die "SHA256SUMS is not up to date, see CONTRIBUTING.md"
sh scripts/test_repo.sh || die "scripts/test_repo.sh failed"

echo; [ -z "$dry" ] || echo "dry run, every check passed. A release would now run:"
run git tag -a "$TAG" -m "$TAG" "$head"
run git push origin "$TAG" || die "$TAG is only here, nothing is published: git tag -d $TAG, then start again"
run gh release create "$TAG" --title "$TAG" --notes-file "$NOTES" "$@" || die "$TAG is on origin, but has no release yet: repeat this last command"
