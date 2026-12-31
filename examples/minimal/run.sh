#!/usr/bin/env bash
# End-to-end minimal example: index a toy repo, retrieve evidence, print it.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$here/repo"
workdir="$repo/context-map"
plan_json="$workdir/plan-quick.json"
ace_lite="${ACE_LITE_BIN:-ace-lite}"
python_bin="${PYTHON:-python}"

cleanup() {
  rm -rf "$workdir"
}
trap cleanup EXIT

mkdir -p "$workdir"
"$ace_lite" index --root "$repo" --output "$workdir/index.json"
"$ace_lite" plan-quick \
  --query "where is the withdrawal allowlist enforced" \
  --root "$repo" \
  --top-k 3 \
  --output-json "$plan_json" >/dev/null
"$python_bin" "$here/print_evidence.py" "$plan_json"
