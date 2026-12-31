#!/usr/bin/env bash
# Verify that the frozen 4e80ac2 source archive is reproducible.
#
# The archived file (artifacts/p1_recall_plan/freeze_4e80ac2/ace-lite-4e80ac2.tar.gz)
# is no longer committed: it is a plain `git archive` of commit 4e80ac2 restricted
# to `src tests pyproject.toml` with prefix `ace-lite-4e80ac2/`. This script rebuilds
# it and compares the result against the pinned checksums in
# artifacts/p1_recall_plan/freeze_4e80ac2/FREEZE.md.
#
# Usage:
#   scripts/rebuild_freeze_4e80ac2.sh [--check] [--root DIR] [--out-dir DIR]
#                                     [--fetch] [--allow-skip-missing-commit]
#                                     [--keep]
#
#   --check        Rebuild and verify (default mode).
#   --root DIR     Repository root. Defaults to the parent of this script.
#   --out-dir DIR  Where the rebuilt archive is written. Defaults to a temp dir.
#   --fetch        If the pinned commit is missing (e.g. a shallow/filtered CI
#                  clone), fetch tag freeze/p1-recall-4e80ac2 from origin first.
#   --allow-skip-missing-commit
#                  Opt-in only: when the pinned commit cannot be obtained, print
#                  a single "SKIPPED: ..." line and exit 3 (skipped) instead of
#                  failing. Without this flag a missing commit is an error.
#   --keep         Keep the default temp dir and print its path.
#   -h, --help     Show this help.
#
# Exit codes: 0 = verified, 1 = verification failed or commit unavailable,
#             2 = usage error, 3 = skipped (only with --allow-skip-missing-commit).
#
# Level 1 acceptance: rebuilt sha256 equals EXPECTED_SHA256 (byte-identical).
# Level 2 degradation: when a newer zlib emits different deflate bytes, the
# script states the reason and falls back to content equivalence -- per-entry
# sha256 against the git tree at the commit, plus a normalized tar hash
# (name-sorted, mtime/uid/gid zeroed) against EXPECTED_NORMALIZED_SHA256.

set -uo pipefail

COMMIT="4e80ac27e5e435bbcdba5659fa03876613a1a4c4"
COMMIT_SHORT="4e80ac2"
PREFIX="ace-lite-4e80ac2/"
PATHS=(src tests pyproject.toml)
EXPECTED_SHA256="957ab32d24b10dc9f07fa280459123e554b8abcb42779850f50505ff12c4073d"
EXPECTED_NORMALIZED_SHA256="ea2d88c66b68370955dfbbe692b83e47f9f858319b495c774ac176a5adddac43"
EXPECTED_ENTRIES=918
EXPECTED_FILES=880
SOURCE_TAG="freeze/p1-recall-4e80ac2"

usage() {
  sed -n '10,28p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
OUT_DIR=""
KEEP=0
FETCH=0
ALLOW_SKIP=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    --check) shift ;;
    --root) ROOT="${2:-}"; shift 2 ;;
    --root=*) ROOT="${1#*=}"; shift ;;
    --out-dir) OUT_DIR="${2:-}"; shift 2 ;;
    --out-dir=*) OUT_DIR="${1#*=}"; shift ;;
    --fetch) FETCH=1; shift ;;
    --allow-skip-missing-commit) ALLOW_SKIP=1; shift ;;
    --keep) KEEP=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *)
      echo "unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [ -z "$ROOT" ] || ! git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1; then
  echo "FATAL: $ROOT is not a git repository" >&2
  exit 1
fi

CLEANUP_DIR=""
if [ -z "$OUT_DIR" ]; then
  OUT_DIR="$(mktemp -d "${TMPDIR:-/tmp}/freeze-4e80ac2.XXXXXX")" || exit 1
  if [ "$KEEP" -eq 0 ]; then
    CLEANUP_DIR="$OUT_DIR"
  fi
else
  mkdir -p "$OUT_DIR" || exit 1
fi
cleanup() {
  if [ -n "$CLEANUP_DIR" ]; then
    rm -rf "$CLEANUP_DIR"
  fi
}
trap cleanup EXIT

REBUILT="$OUT_DIR/ace-lite-4e80ac2.rebuilt.tar.gz"

echo "repo:     $ROOT"
echo "commit:   $COMMIT"
echo "pathspec: ${PATHS[*]}"
echo "prefix:   $PREFIX"
echo "git:      $(git -C "$ROOT" --version)"

if ! git -C "$ROOT" cat-file -e "${COMMIT}^{commit}" 2>/dev/null && [ "$FETCH" -eq 1 ]; then
  echo "commit $COMMIT is missing; fetching tag $SOURCE_TAG from origin"
  git -C "$ROOT" fetch --no-tags origin "+refs/tags/${SOURCE_TAG}:refs/tags/${SOURCE_TAG}" >/dev/null 2>&1 ||
    git -C "$ROOT" fetch --no-tags origin "$COMMIT" >/dev/null 2>&1 ||
    true
fi

if ! git -C "$ROOT" cat-file -e "${COMMIT}^{commit}" 2>/dev/null; then
  if [ "$ALLOW_SKIP" -eq 1 ]; then
    echo "SKIPPED: pinned commit $COMMIT_SHORT not present (fetch unavailable)"
    exit 3
  fi
  echo "FATAL: commit $COMMIT is not present in $ROOT" >&2
  echo "       The freeze depends on this commit staying reachable; it is pinned by tag $SOURCE_TAG." >&2
  echo "       Fetch it with: git -C \"$ROOT\" fetch origin tag $SOURCE_TAG" >&2
  echo "       Shallow CI clones can pass --fetch to let this script do that." >&2
  echo "       A missing commit is an error on purpose: a check that did not run must not" >&2
  echo "       look green. Only pass --allow-skip-missing-commit to record an explicit skip." >&2
  exit 1
fi

git -C "$ROOT" archive --format=tar.gz --prefix="$PREFIX" "$COMMIT" -- "${PATHS[@]}" > "$REBUILT" || {
  echo "FATAL: git archive failed" >&2
  exit 1
}

GOT_SHA256="$(sha256sum "$REBUILT" | cut -d' ' -f1)"
echo "rebuilt sha256:  $GOT_SHA256"
echo "expected sha256: $EXPECTED_SHA256"

ENTRIES="$(tar -tzf "$REBUILT" | wc -l)"
FILES="$(
  tar -tzf "$REBUILT" | while IFS= read -r entry; do
    case "$entry" in
      */) ;;
      *) printf '%s\n' "$entry" ;;
    esac
  done | wc -l
)"
echo "entries: $ENTRIES (expected $EXPECTED_ENTRIES), files: $FILES (expected $EXPECTED_FILES)"
if [ "$ENTRIES" -ne "$EXPECTED_ENTRIES" ] || [ "$FILES" -ne "$EXPECTED_FILES" ]; then
  echo "FAIL: archive entry count drifted; the pathspec or prefix no longer matches the freeze" >&2
  exit 1
fi

if [ "$GOT_SHA256" = "$EXPECTED_SHA256" ]; then
  echo "VERDICT: byte-identical rebuild (level 1: exact bytes)"
  exit 0
fi

echo "VERDICT: byte difference, degrading to content equivalence"
echo "reason:  gzip output depends on the zlib deflate implementation/version; the"
echo "         archive payload (paths, file bytes, order) is still checked below."

X="$OUT_DIR/x-rebuilt"
Y="$OUT_DIR/x-reference"
rm -rf "$X" "$Y"
mkdir -p "$X" "$Y"
tar -xzf "$REBUILT" -C "$X" || exit 1
git -C "$ROOT" archive --format=tar --prefix="$PREFIX" "$COMMIT" -- "${PATHS[@]}" | tar -xf - -C "$Y" || exit 1

( cd "$X" && find ace-lite-4e80ac2 -type f -print0 | sort -z | xargs -0 sha256sum ) > "$OUT_DIR/entries-rebuilt.txt"
( cd "$Y" && find ace-lite-4e80ac2 -type f -print0 | sort -z | xargs -0 sha256sum ) > "$OUT_DIR/entries-reference.txt"
if ! diff -u "$OUT_DIR/entries-reference.txt" "$OUT_DIR/entries-rebuilt.txt"; then
  echo "FAIL: per-entry content differs from commit $COMMIT" >&2
  exit 1
fi
echo "per-entry: all $FILES files identical to the git tree at $COMMIT_SHORT"

NORM_ARGS=(--sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner --format=gnu)
GOT_NORMALIZED="$(tar "${NORM_ARGS[@]}" -cf - -C "$X" ace-lite-4e80ac2 | sha256sum | cut -d' ' -f1)"
echo "normalized tar:  $GOT_NORMALIZED"
echo "expected normal: $EXPECTED_NORMALIZED_SHA256"
if [ "$GOT_NORMALIZED" != "$EXPECTED_NORMALIZED_SHA256" ]; then
  echo "FAIL: normalized tar differs; the payload is not content-equivalent" >&2
  exit 1
fi

echo "VERDICT: content-equivalent, byte difference is compressor/toolchain only (level 2)"
exit 0
