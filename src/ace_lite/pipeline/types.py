from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from time import perf_counter
from typing import Any

StageCallable = Callable[["StageContext"], dict[str, Any]]

# Canonical StageContext.state keys for cross-stage payloads.
# Values are the historical wire keys; constants only prevent drift.
STATE_MEMORY = "memory"
STATE_INDEX = "index"
STATE_REPOMAP = "repomap"
STATE_AUGMENT = "augment"
STATE_SKILLS = "skills"
STATE_HISTORY_CHANNEL = "history_channel"
STATE_CONTEXT_REFINE = "context_refine"
STATE_SOURCE_PLAN = "source_plan"
STATE_VALIDATION = "validation"
STATE_TEMPORAL = "temporal"
STATE_BENCHMARK_FILTERS = "benchmark_filters"
STATE_POLICY = "__policy"
STATE_INDEX_FILES = "__index_files"
STATE_VCS_WORKTREE = "__vcs_worktree"
STATE_AGENT_LOOP = "_agent_loop"
STATE_AGENT_LOOP_RETRIEVAL_REFINEMENT = "_agent_loop_retrieval_refinement"
STATE_BRANCH_VALIDATION_ARCHIVE = "_branch_validation_archive"
STATE_CONTRACT_ERRORS = "_contract_errors"
STATE_LONG_TERM_CAPTURE = "_long_term_capture"
STATE_PLUGIN_ACTION_LOG = "_plugin_action_log"
STATE_PLUGIN_CONFLICTS = "_plugin_conflicts"
STATE_PLUGIN_FAILURES = "_plugin_failures"
STATE_PLUGIN_POLICY_STAGE = "_plugin_policy_stage"
STATE_SKILLS_ROUTE = "_skills_route"
STATE_VALIDATION_PATCH_ARTIFACT = "_validation_patch_artifact"
STATE_VALIDATION_PATCH_ARTIFACTS = "_validation_patch_artifacts"



@dataclass(slots=True)
class StageContext:
    query: str
    repo: str
    root: str
    state: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class StageEvent:
    stage: str
    when: str
    context: StageContext
    payload: dict[str, Any]


@dataclass(slots=True)
class StagePatch:
    patch: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class StageMetric:
    stage: str
    elapsed_ms: float
    plugins: list[str] = field(default_factory=list)
    tags: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class StageDescriptor:
    name: str
    contract_enforced: bool = True
    order: int = 0
    handler: StageCallable | None = field(default=None, compare=False, repr=False)

    def with_handler(self, handler: StageCallable) -> StageDescriptor:
        return replace(self, handler=handler)


def run_stage(stage_name: str, func: StageCallable, ctx: StageContext) -> tuple[dict[str, Any], float]:
    started = perf_counter()
    payload = func(ctx)
    elapsed_ms = (perf_counter() - started) * 1000.0
    return payload, elapsed_ms


__all__ = [
    "STATE_AGENT_LOOP",
    "STATE_AGENT_LOOP_RETRIEVAL_REFINEMENT",
    "STATE_AUGMENT",
    "STATE_BENCHMARK_FILTERS",
    "STATE_BRANCH_VALIDATION_ARCHIVE",
    "STATE_CONTEXT_REFINE",
    "STATE_CONTRACT_ERRORS",
    "STATE_HISTORY_CHANNEL",
    "STATE_INDEX",
    "STATE_INDEX_FILES",
    "STATE_LONG_TERM_CAPTURE",
    "STATE_MEMORY",
    "STATE_PLUGIN_ACTION_LOG",
    "STATE_PLUGIN_CONFLICTS",
    "STATE_PLUGIN_FAILURES",
    "STATE_PLUGIN_POLICY_STAGE",
    "STATE_POLICY",
    "STATE_REPOMAP",
    "STATE_SKILLS",
    "STATE_SKILLS_ROUTE",
    "STATE_SOURCE_PLAN",
    "STATE_TEMPORAL",
    "STATE_VALIDATION",
    "STATE_VALIDATION_PATCH_ARTIFACT",
    "STATE_VALIDATION_PATCH_ARTIFACTS",
    "STATE_VCS_WORKTREE",
    "StageCallable",
    "StageContext",
    "StageDescriptor",
    "StageEvent",
    "StageMetric",
    "StagePatch",
    "run_stage",
]
