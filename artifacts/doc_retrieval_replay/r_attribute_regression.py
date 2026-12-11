"""Attribute the regression to one of the two patches.

The gate reports a net gain (section 2->4, answer 2->3, mrr 0.352976->0.387143)
but with two lost hits:
    refs    legacy-zstd-decode   lost file_hit
    snippet mcp-child-reaping    lost symbol_hit
    snippet legacy-zstd-decode   lost file_hit

Two changes were in the tree: the narrow routing predicate (policy.py) and the
priors gating fix (priors.py). Each is applied alone to see which one costs the
hits, so the answer is measured rather than argued.

The narrow-routing arm is now retired: `patch_narrow_routing.py` was removed in
f8228f6 once this question was settled (KNOWN_CEILINGS 3.2 -- applied alone it
flips one question, zero gain and zero regression on the frozen set). The arm is
skipped when the patch is absent so this probe stays runnable; the baseline arm
still measures and still matters.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CORPUS_REPO = Path(r"D:\Dev\dsh-rust")
CORPUS_SHA = "5583019fc913689cfbbca9717e358d2745ca1b2c"
FILES = (
    "src/ace_lite/index_stage/policy.py",
    "src/ace_lite/index_stage/priors.py",
)


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=ROOT)


def _prepare(target: Path) -> Path:
    archive = target / "corpus.zip"
    proc = subprocess.run(
        ["git", "-C", str(CORPUS_REPO), "archive", "-o", str(archive), CORPUS_SHA],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise SystemExit(f"git archive failed: {proc.stderr}")
    corpus = target / "corpus"
    corpus.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(corpus)
    if not (corpus / "docs" / "directory-conventions.md").is_file():
        raise SystemExit("corpus extraction incomplete")
    return corpus


def _run(corpus: Path, mode: str, out: Path) -> dict:
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(HERE / "run_gate.py"),
         str(corpus), str(out), mode],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    if not out.is_file():
        raise SystemExit(f"gate run failed ({mode}):\n{proc.stderr[-1500:]}")
    return json.loads(out.read_text(encoding="utf-8"))


def _summary(doc: dict) -> str:
    s = doc["summary"]
    return (
        f"file {s['file_hits']}/{s['file_n']}  section {s['section_hits']}/{s['section_n']}  "
        f"symbol {s['symbol_hits']}/{s['symbol_n']}  answer {s['answer_visible']}/{s['answer_n']}  "
        f"mrr {s['mrr']}"
    )


def _hits(doc: dict) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for column in ("file_hit", "section_hit", "symbol_hit", "answer_visible"):
        out[column] = {r["case_id"] for r in doc["rows"] if r.get(column)}
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: r_attribute_regression.py <output.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    # Current tree state, to restore afterwards. A clean tree has nothing to
    # stash; in that case stash push succeeds but leaves no entry, so popping
    # would emit a misleading "No stash entries found" warning.
    stash = _git("stash", "push", "--", *FILES)
    if stash.returncode != 0:
        raise SystemExit(f"could not stash: {stash.stderr}")
    stashed = "No local changes" not in stash.stdout

    arms: dict[str, dict] = {}
    try:
        with tempfile.TemporaryDirectory(prefix="attr-") as tmp:
            corpus = _prepare(Path(tmp))

            def measure(name: str) -> None:
                results = {}
                for mode in ("refs", "snippet"):
                    results[mode] = _run(
                        corpus, mode, Path(tmp) / f"{name}-{mode}.json"
                    )
                arms[name] = results
                print(f"[{name}]")
                for mode, doc in results.items():
                    print(f"   {mode:8} {_summary(doc)}")

            measure("baseline")

            # Apply patch 1 only (narrow routing), unless that arm is retired.
            narrow_patch = HERE / "patch_narrow_routing.py"
            if not narrow_patch.is_file():
                print(
                    "skip routing-only arm: patch_narrow_routing.py was removed in "
                    "f8228f6 (KNOWN_CEILINGS 3.2); baseline arm still measured"
                )
            else:
                original_policy = (ROOT / FILES[0]).read_text(encoding="utf-8")
                patched = subprocess.run(
                    [sys.executable, "-X", "utf8", str(narrow_patch)],
                    capture_output=True, text=True, cwd=ROOT,
                )
                if patched.returncode != 0:
                    raise SystemExit(f"narrow routing patch failed: {patched.stderr}")
                measure("routing-only")
                (ROOT / FILES[0]).write_text(original_policy, encoding="utf-8")
    finally:
        if stashed:
            restore = _git("stash", "pop")
            if restore.returncode != 0:
                print(f"WARNING: stash pop failed: {restore.stderr}", file=sys.stderr)

    baseline = arms["baseline"]
    routing = arms.get("routing-only", {})

    regressions: list[str] = []
    for mode in ("refs", "snippet"):
        if mode not in routing:
            continue
        base_hits = _hits(baseline[mode])
        route_hits = _hits(routing[mode])
        for column, base_set in base_hits.items():
            lost = sorted(base_set - route_hits[column])
            if lost:
                regressions.append(f"routing-only {mode}: {column} lost {lost}")

    report = {
        "baseline": {m: baseline[m]["summary"] for m in baseline},
        "routing_only": {m: routing[m]["summary"] for m in routing},
        "routing_regressions": regressions,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print("\nrouting-only regressions:", regressions or "none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
