"""Versioned en->zh concept mapping for the docs channel.

Why this exists: the section index now carries CJK bigrams, so a Chinese section
is matchable -- but only if the query brings Chinese tokens. An English question
("which directory is allowed at each stage") shares no token with
"阶段门：目录何时允许存在" until the concepts are mapped.

Rules this data obeys (plan D4, and enforced by a guard test):

* entries are genre-level concept pairs -- a single concept word from one
  language to its equivalent in the other. Never a whole question, never a case
  id, never a section title copied from a test document.
* every entry records provenance: ``generic`` for pairs that hold in any
  Chinese codebase documentation, ``repo`` for pairs read off headings in this
  repository.
* the version string participates in the section cache key, so changing the map
  invalidates cached rankings rather than silently reusing old ones.
"""

from __future__ import annotations

MAPPING_VERSION = "concept-map-v1"

# (source concept, tuple of target concepts, provenance)
CONCEPT_MAP: tuple[tuple[str, tuple[str, ...], str], ...] = (
    # structure / layout
    ("stage", ("阶段",), "generic"),
    ("phase", ("阶段",), "generic"),
    ("gate", ("阶段门", "门"), "repo"),
    ("migration", ("迁移",), "generic"),
    ("directory", ("目录",), "generic"),
    ("folder", ("目录",), "generic"),
    ("allowed", ("允许", "可以"), "generic"),
    ("permitted", ("允许",), "generic"),
    ("forbidden", ("禁止", "不允许"), "generic"),
    ("rules", ("规则", "规范"), "generic"),
    ("rule", ("规则", "规范"), "generic"),
    ("convention", ("规范", "约定"), "generic"),
    ("constraint", ("约束",), "generic"),
    ("inventory", ("清单",), "repo"),
    ("table", ("表", "表格"), "generic"),
    ("list", ("清单", "列表"), "generic"),
    ("layout", ("布局", "结构"), "generic"),
    # dependency / layering
    ("dependency", ("依赖",), "generic"),
    ("dependencies", ("依赖",), "generic"),
    ("depend", ("依赖",), "generic"),
    ("direction", ("方向",), "generic"),
    ("layer", ("层", "分层"), "generic"),
    ("layers", ("层", "分层"), "generic"),
    ("port", ("端口",), "repo"),
    # reuse policy
    ("reuse", ("复用",), "repo"),
    ("grade", ("档",), "repo"),
    ("license", ("许可证",), "repo"),
    ("source", ("来源",), "generic"),
    # architecture / ownership
    ("architect", ("架构",), "generic"),
    ("architecture", ("架构",), "generic"),
    ("owner", ("所有者", "归属"), "repo"),
    ("ownership", ("所有者", "归属"), "repo"),
    ("session", ("会话",), "generic"),
    ("event", ("事件",), "generic"),
    ("envelope", ("封套",), "repo"),
    ("persist", ("持久化",), "generic"),
    ("persistence", ("持久化",), "generic"),
    ("storage", ("存储",), "generic"),
    ("snapshot", ("快照",), "generic"),
    ("projection", ("投影",), "generic"),
    # web / security / capabilities
    ("auth", ("认证",), "generic"),
    ("authentication", ("认证",), "generic"),
    ("transport", ("传输",), "generic"),
    ("contract", ("契约", "合同"), "repo"),
    ("capability", ("能力",), "repo"),
    ("capabilities", ("能力",), "repo"),
    ("approval", ("审批", "批准"), "generic"),
    ("permission", ("权限",), "generic"),
    ("trap", ("陷阱",), "repo"),
    ("mock", ("mock",), "repo"),
    ("test", ("测试",), "generic"),
    ("validation", ("校验", "验证"), "generic"),
    ("acceptance", ("验收",), "repo"),
    ("deliverable", ("交付", "交付物"), "repo"),
)

_BY_SOURCE: dict[str, tuple[str, ...]] = {
    source: targets for source, targets, _provenance in CONCEPT_MAP
}


def expansion_terms(term: str) -> tuple[str, ...]:
    """Return the mapped concepts for one query term, or an empty tuple."""
    return _BY_SOURCE.get(str(term or "").strip().lower(), ())


def expand_query_terms(
    terms: list[str],
    *,
    extra_per_term: int = 2,
) -> tuple[list[str], dict[str, tuple[str, ...]]]:
    """Expand query terms with mapped concepts.

    Returns the original list plus appended concepts, and a record of what was
    applied so a replay can audit the expansion.
    """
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
    "expand_query_terms",
    "expansion_terms",
]
