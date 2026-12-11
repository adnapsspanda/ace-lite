"""M2 / WS-B: cross-language concept mapping, as a read-only experiment.

The failure being fixed: `doc-stage-gate` asks in English
("which directory is allowed to exist at each stage") and the answering section
is Chinese ("7. 阶段门：目录何时允许存在"). The query tokens therefore miss the
section entirely -- at full-pool ranking the section does not appear *at all*.

Experiment (a) from the plan: inject a versioned en->zh concept map into the
query tokens. This module holds the *candidate* map for the experiment only; it
is not imported by production code and changes nothing on import.

Rules this file obeys (plan D4):
* entries are genre-level concept pairs (stage, dependency, rules, allowed...),
  never a full question and never a case id;
* every entry records where it came from;
* a guard test scans this file for frozen question text.
"""

from __future__ import annotations

# Version is part of the cache key when this lands for real (plan M2.2).
MAPPING_VERSION = "concept-map-v1"

# (source term, tuple of target terms, provenance)
# `provenance` is "generic" for concepts that hold in any Chinese codebase doc,
# and "repo" for pairs read off this repository's own headings.
CONCEPT_MAP: tuple[tuple[str, tuple[str, ...], str], ...] = (
    # stage gates / phases
    ("stage", ("阶段",), "generic"),
    ("phase", ("阶段",), "generic"),
    ("gate", ("阶段门",), "repo"),
    ("migration", ("迁移",), "generic"),
    ("directory", ("目录",), "generic"),
    ("allowed", ("允许", "禁止"), "generic"),
    ("forbidden", ("禁止",), "generic"),
    ("rules", ("规则", "规范"), "generic"),
    ("convention", ("规范", "约定"), "generic"),
    ("constraint", ("约束",), "generic"),
    ("inventory", ("清单", "清单表"), "repo"),
    ("list", ("清单",), "generic"),
    # dependency / layering
    ("dependency", ("依赖",), "generic"),
    ("dependencies", ("依赖",), "generic"),
    ("direction", ("方向",), "generic"),
    ("layer", ("层", "分层"), "generic"),
    ("layers", ("层", "分层"), "generic"),
    # reuse policy
    ("reuse", ("复用",), "repo"),
    ("grade", ("档",), "repo"),
    ("forbidden", ("禁止",), "repo"),
    ("license", ("许可证",), "repo"),
    # architecture / ownership
    ("architect", ("架构",), "generic"),
    ("owner", ("所有者",), "repo"),
    ("ownership", ("所有者", "归属"), "repo"),
    ("session", ("会话", "Session"), "generic"),
    ("event", ("事件",), "generic"),
    ("envelope", ("封套",), "repo"),
    ("persist", ("持久化",), "generic"),
    ("storage", ("存储",), "generic"),
    # web / auth
    ("auth", ("认证",), "generic"),
    ("authentication", ("认证",), "generic"),
    ("transport", ("传输",), "generic"),
    ("contract", ("契约", "合同"), "repo"),
    ("capability", ("能力",), "repo"),
)


def expansion_terms(term: str) -> tuple[str, ...]:
    """Return the mapped target terms for one query term."""
    lowered = str(term or "").strip().lower()
    for source, targets, _provenance in CONCEPT_MAP:
        if source == lowered:
            return targets
    return ()


def expand_terms(
    terms: list[str], *, extra_per_term: int = 1
) -> tuple[list[str], dict[str, tuple[str, ...]]]:
    """Return original terms plus at most `extra_per_term` mapped terms each."""
    expanded = list(terms)
    applied: dict[str, tuple[str, ...]] = {}
    for term in terms:
        targets = expansion_terms(term)[: max(0, int(extra_per_term))]
        if not targets:
            continue
        applied[term] = targets
        for target in targets:
            if target not in expanded:
                expanded.append(target)
    return expanded, applied


__all__ = [
    "CONCEPT_MAP",
    "MAPPING_VERSION",
    "expand_terms",
    "expansion_terms",
]
