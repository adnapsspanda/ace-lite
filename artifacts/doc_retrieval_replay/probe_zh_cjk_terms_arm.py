"""Would giving `extract_terms` real Chinese tokens improve Chinese recall?

Measured problem: `extract_terms` uses `re.findall(r"[a-z0-9_]+", query_lower)` to
pull raw tokens from the query, which extracts nothing from Chinese. Chinese
questions therefore reach the rankers with either an empty term list or only the
English tokens produced by the compound-phrase table:

    每个阶段哪些目录被允许存在   -> []                                  (no signal)
    检索里有什么规则             -> []                                  (no signal)
    会话存储在哪里实现           -> []                                  (no signal)
    哪些依赖方向在 crate 之间被允许 -> ['crate']                        (one word)

The M3 fix already built `cjk_tokens()` (bigrams + whole run) for *section* tokens
in `docs_channel_loading`; section headings gained Chinese matchability, but query
terms never did. This probe tests the symmetric repair on the query side.

Method: patch the real `extract_terms` at its binding sites so it also emits CJK
bigrams from the query, then run the real plan entry on the Chinese set and compare
against the unpatched run. No routing and no scoring is reimplemented -- only the
term list changes, exactly as a production change would.

Verdict rule (charter 3.1): any lost hit makes it a regression regardless of totals.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from cases_zh import CHINESE_CASES, CHINESE_VERDICT_QUERIES  # noqa: E402
from known_ceilings import prepare  # noqa: E402

TOP_K = 8
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")


def cjk_query_tokens(query: str, min_len: int = 2) -> list[str]:
    """Bigrams plus the whole run -- the same shape M3 used for sections.

    Whole run first so a short heading-like phrase stays matchable, then bigrams.
    """
    out: list[str] = []
    runs = _CJK_RUN_RE.findall(str(query or ""))
    for run in runs:
        if len(run) >= min_len and run not in out:
            out.append(run)
    for run in runs:
        for i in range(len(run) - 1):
            bigram = run[i : i + 2]
            if bigram not in out:
                out.append(bigram)
    return out


def _merge_like_add_token(base: list[str], extra: list[str]) -> list[str]:
    """Merge CJK terms the way `add_token` would: dedup, stopword-check, cap.

    The first version of this probe appended bigrams directly, which bypassed
    `_STOPWORDS`, the duplicate check and `EXTRACT_TERMS_MAX`. That made the
    measured regression a property of the probe rather than of the idea, so this
    version routes the additions through the same rules the real code uses.
    """
    from ace_lite.index_stage.terms import _STOPWORDS
    from ace_lite.scoring_config import EXTRACT_TERMS_MAX

    seen = set(base)
    out = list(base)
    for token in extra:
        if len(out) >= EXTRACT_TERMS_MAX:
            break
        if not token or len(token) < 2:
            continue
        if token in _STOPWORDS or token in seen:
            continue
        seen.add(token)
        out.append(token)
    return out


def run_set(root: Path) -> dict[str, dict[str, object]]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    out: dict[str, dict[str, object]] = {}
    for truth in CHINESE_CASES:
        query = CHINESE_VERDICT_QUERIES[truth.case_id]
        index = run_plan(
            root=str(root),
            repo="dsh-rust",
            skills_dir=str(root / "skills"),
            top_k_files=TOP_K,
            chunk_disclosure="refs",
            query=query,
        )["index"]
        files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
        targets = tuple(str(p) for p in (truth.files or ()))
        out[truth.case_id] = {
            "file_hit": any(p in targets for p in files[:TOP_K]),
            "files": files[:TOP_K],
            "rank": next((files.index(p) + 1 for p in targets if p in files[:TOP_K]), 0),
        }
    return out


def install_cjk_terms() -> None:
    """Add CJK bigrams to the real term list at every binding site."""
    import ace_lite.index_stage.terms as terms_mod

    original = terms_mod.extract_terms

    def with_cjk(*, query: str, memory_stage: dict, query_expansion_enabled=None):
        terms = original(
            query=query,
            memory_stage=memory_stage,
            query_expansion_enabled=query_expansion_enabled,
        )
        return _merge_like_add_token(list(terms), cjk_query_tokens(query))

    terms_mod.extract_terms = with_cjk
    for mod_name in (
        "ace_lite.retrieval_shared",
        "ace_lite.index_stage.feedback",
        "ace_lite.index_stage.feedback_store",
    ):
        try:
            mod = __import__(mod_name, fromlist=["extract_terms"])
        except ImportError:
            continue
        if hasattr(mod, "extract_terms"):
            mod.extract_terms = with_cjk


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_zh_cjk_terms_arm.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    with tempfile.TemporaryDirectory(prefix="cjkarm-") as tmp:
        root = prepare(Path(tmp))
        print("baseline arm ...")
        baseline = run_set(root)

        print("installing CJK query terms ...")
        install_cjk_terms()
        print("CJK arm ...")
        patched = run_set(root)

    base_hits = sum(1 for r in baseline.values() if r["file_hit"])
    patched_hits = sum(1 for r in patched.values() if r["file_hit"])

    losses, gains = [], []
    for cid, row in baseline.items():
        before, after = row["file_hit"], patched[cid]["file_hit"]
        if before and not after:
            losses.append(cid)
        elif after and not before:
            gains.append(cid)

    report = {
        "zh_file_hits_baseline": base_hits,
        "zh_file_hits_cjk_terms": patched_hits,
        "losses": losses,
        "gains": gains,
        "per_case": {
            cid: {
                "before": baseline[cid]["file_hit"],
                "before_rank": baseline[cid]["rank"],
                "after": patched[cid]["file_hit"],
                "after_rank": patched[cid]["rank"],
            }
            for cid in baseline
        },
        "verdict": (
            "REGRESSION: drops a hit -> reject"
            if losses
            else ("clean gain" if gains else "no change")
        ),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"\nzh file hits: baseline={base_hits}/5  cjk_terms={patched_hits}/5")
    for cid, row in report["per_case"].items():
        mark = "+" if (row["after"] and not row["before"]) else ("-" if (row["before"] and not row["after"]) else " ")
        print(f"  {mark} {cid:36} {row['before']!s:5}->{row['after']!s:5} rank {row['before_rank']}->{row['after_rank']}")
    print(f"losses={losses or 'none'} gains={gains or 'none'}")
    print(f"VERDICT: {report['verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
