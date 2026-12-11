"""N1: the regression gate, runnable as one command.

M1-M6 produced six probes that each answered one question once. That is a
research archive, not a gate: nothing today stops the numbers from drifting.
This module is the gate -- it runs the frozen case set in both disclosure modes
on a cold corpus copy and compares every column against a checked-in baseline.

Exit code is non-zero on any of:
  * a column regressing below its baseline,
  * an individual case losing a hit it used to have,
  * the baseline file being missing or unreadable.

It deliberately does not require a frozen *corpus*: the DSH snapshot is
downloaded from git on each run, so the gate measures the engine and not a
stale checkout.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

CORPUS_REPO = Path(r"D:\Dev\dsh-rust")
CORPUS_SHA = "5583019fc913689cfbbca9717e358d2745ca1b2c"
DEFAULT_BASELINE = HERE / "regression_baseline.json"
# `refs`/`snippet` are the frozen English set in two disclosure modes; `zh` is
# the separate Chinese set; `para` is the paraphrase holdout from cases_v2.
# Same comparison logic, different case file, because a case set no gate reads
# has no gate at all -- which is how the Chinese defect and the unmeasured
# paraphrase pairs both survived.
MODES = ("refs", "snippet", "zh", "para")
# Summary counters are plural, per-case fields are singular. Conflating the two
# silently disabled the per-case half of this gate once already.
SUMMARY_COLUMNS = (
    "file_hits",
    "section_hits",
    "symbol_hits",
    "answer_visible",
)
CASE_COLUMNS = (
    "file_hit",
    "section_hit",
    "symbol_hit",
    "answer_visible",
)
# Paraphrase layering, compared directionally: `both` must not shrink and
# `neither` must not grow. Defining them explicitly is what stops one layer from
# masking the other behind a single total.
PARA_LAYER_COLUMNS = ("para_both", "para_neither")


def _prepare_corpus(target: Path) -> Path:
    """Unpack the pinned corpus into `target`.

    Uses zipfile rather than shelling out to Expand-Archive: the shell path
    failed silently once and produced an all-zero baseline, which is exactly the
    kind of quiet corruption a gate must not have.
    """
    if not CORPUS_REPO.is_dir():
        raise SystemExit(f"corpus repo not found: {CORPUS_REPO}")
    archive = target / "corpus.zip"
    proc = subprocess.run(
        ["git", "-C", str(CORPUS_REPO), "archive", "-o", str(archive), CORPUS_SHA],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise SystemExit(f"git archive failed: {proc.stderr.strip()}")
    if not archive.is_file():
        raise SystemExit(f"archive not written: {archive}")

    corpus = target / "corpus"
    corpus.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(corpus)

    # Fail loudly rather than run a gate against an empty tree.
    probe = corpus / "docs" / "directory-conventions.md"
    if not probe.is_file():
        raise SystemExit(
            f"corpus extraction produced no expected files (missing {probe}); "
            "refusing to record a baseline from it"
        )
    return corpus


def _run_mode(corpus: Path, mode: str, output: Path) -> dict[str, Any]:
    if mode == "zh":
        # The Chinese set has its own runner and its own case file, so adding it
        # here cannot disturb the English baseline. It exists because the frozen
        # set holds 20 English questions and zero Chinese ones, which is why a
        # Chinese word-table defect survived every gate until it was found by
        # reading the source.
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(HERE / "run_zh_cases.py"),
             str(corpus), str(output)],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
    elif mode == "para":
        # The paraphrase holdout. Its judged column is not "how many questions
        # did we answer" but "do the two phrasings of each question still agree",
        # so it has its own runner that emits per-pair consistency.
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(HERE / "run_paraphrase_cases.py"),
             str(corpus), str(output)],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
    else:
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(HERE / "run_gate.py"),
             str(corpus), str(output), mode],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
    if not output.is_file():
        raise SystemExit(
            f"gate run failed for {mode}:\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}"
        )
    return json.loads(output.read_text(encoding="utf-8"))


def _case_map(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["case_id"]: row for row in report.get("rows", [])}


def compare(
    *, baseline: dict[str, Any], current: dict[str, dict[str, Any]]
) -> list[str]:
    """Return a list of human-readable problems; empty means the gate passed.

    Per-case comparison is authoritative: a summary numerator can stay the same
    while one case gains a hit and another loses it, and that swap is exactly
    the kind of regression this gate exists to catch. Summary totals are checked
    too, but only as a secondary signal.
    """
    problems: list[str] = []
    for mode in MODES:
        base_mode = baseline.get("modes", {}).get(mode)
        cur_mode = current.get(mode)
        if not base_mode or not cur_mode:
            problems.append(f"{mode}: missing baseline or current result")
            continue

        base_cases = _case_map(base_mode)
        cur_cases = _case_map(cur_mode)

        missing_cases = sorted(set(base_cases) - set(cur_cases))
        for case_id in missing_cases:
            problems.append(f"{mode}: {case_id} disappeared from the result")

        for case_id, cur in cur_cases.items():
            old = base_cases.get(case_id)
            if not old:
                continue
            for column in CASE_COLUMNS:
                if old.get(column) and not cur.get(column):
                    problems.append(f"{mode}: {case_id} lost {column}")

        base_sum = base_mode["summary"]
        cur_sum = cur_mode["summary"]
        for column in SUMMARY_COLUMNS:
            before = int(base_sum.get(column, 0))
            after = int(cur_sum.get(column, 0))
            if after < before:
                problems.append(
                    f"{mode}: {column} regressed {before} -> {after}"
                )

        # `para` layers its cases into both / a_only / b_only / neither, and a
        # single numerator hides the difference: `both` and `neither` used to
        # score the same, so 2 both + 4 neither read as 6/11 and a pair sliding
        # from "both delivered" to "both missed" was invisible. These sub-counters
        # make the layers compared in their own right, so neither can grow at the
        # expense of the other.
        for column in PARA_LAYER_COLUMNS:
            before = int(base_sum.get(column, 0) or 0)
            after = int(cur_sum.get(column, 0) or 0)
            # `both` must not shrink; `neither` must not grow. The other two
            # layers are wording-sensitivity and may move in either direction
            # without being a delivery regression, so only their totals matter.
            if column == "para_both" and after < before:
                problems.append(f"{mode}: {column} shrank {before} -> {after}")
            elif column == "para_neither" and after > before:
                problems.append(f"{mode}: {column} grew {before} -> {after}")
    return problems


def main(argv: list[str]) -> int:
    write_baseline = "--write-baseline" in argv
    baseline_path = DEFAULT_BASELINE
    for arg in argv[1:]:
        if arg.endswith(".json") and not arg.startswith("--"):
            baseline_path = Path(arg)

    with tempfile.TemporaryDirectory(prefix="ace-gate-") as tmp:
        root = Path(tmp)
        corpus = _prepare_corpus(root)
        current: dict[str, Any] = {}
        for mode in MODES:
            current[mode] = _run_mode(corpus, mode, root / f"{mode}.json")

    summary = {
        mode: {
            "summary": current[mode]["summary"],
            "rows": current[mode]["rows"],
        }
        for mode in MODES
    }

    if write_baseline:
        # A baseline of all zeroes means the corpus or the engine was broken
        # when it was taken. Refuse to record it: a gate calibrated to zero can
        # never fail, which is worse than having no gate.
        for mode in MODES:
            s = summary[mode]["summary"]
            if int(s.get("file_hits", 0)) == 0:
                print(
                    f"refusing to write a baseline: {mode} recorded 0 file hits, "
                    "which means the corpus or the run was broken",
                    file=sys.stderr,
                )
                return 3
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(
            json.dumps(
                {"corpus_sha": CORPUS_SHA, "modes": summary},
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"wrote baseline: {baseline_path}")
        for mode in MODES:
            s = summary[mode]["summary"]
            print(
                f"  {mode:8} file={s['file_hits']}/{s['file_n']} "
                f"section={s['section_hits']}/{s['section_n']} "
                f"symbol={s['symbol_hits']}/{s['symbol_n']} "
                f"answer={s['answer_visible']}/{s['answer_n']} mrr={s['mrr']}"
            )
        return 0

    if not baseline_path.is_file():
        print(
            f"baseline missing: {baseline_path}\n"
            "Run with --write-baseline once to create it.",
            file=sys.stderr,
        )
        return 2

    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    problems = compare(baseline=baseline, current=summary)

    for mode in MODES:
        s = summary[mode]["summary"]
        print(
            f"{mode:8} file={s['file_hits']}/{s['file_n']} "
            f"section={s['section_hits']}/{s['section_n']} "
            f"symbol={s['symbol_hits']}/{s['symbol_n']} "
            f"answer={s['answer_visible']}/{s['answer_n']} mrr={s['mrr']}"
        )
        if "para_both" in s:
            print(
                f"{'':8} layers: both={s['para_both']} a_only={s['para_a_only']} "
                f"b_only={s['para_b_only']} neither={s['para_neither']} "
                f"(both = delivery; neither = recall gap, not wording)"
            )

    if problems:
        print("\nGATE FAILED:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("\nGATE PASSED: no column regressed and no case lost a hit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
