from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ace_lite.pipeline.types import (
    STATE_INDEX,
    STATE_POLICY,
    STATE_SOURCE_PLAN,
    STATE_VALIDATION_PATCH_ARTIFACT,
)


@dataclass(slots=True)
class OrchestratorValidationRuntime:
    source_plan_stage: dict[str, Any]
    index_stage: dict[str, Any]
    policy_name: str
    policy_version: str
    patch_artifact: dict[str, Any] | None


def build_orchestrator_validation_runtime(
    *, ctx_state: dict[str, Any]
) -> OrchestratorValidationRuntime:
    source_plan_stage = (
        ctx_state.get(STATE_SOURCE_PLAN, {})
        if isinstance(ctx_state.get(STATE_SOURCE_PLAN), dict)
        else {}
    )
    index_stage = (
        ctx_state.get(STATE_INDEX, {})
        if isinstance(ctx_state.get(STATE_INDEX), dict)
        else {}
    )
    policy = (
        ctx_state.get(STATE_POLICY, {})
        if isinstance(ctx_state.get(STATE_POLICY), dict)
        else {}
    )
    patch_artifact = ctx_state.get(STATE_VALIDATION_PATCH_ARTIFACT)
    if not isinstance(patch_artifact, dict):
        patch_artifact = None
    return OrchestratorValidationRuntime(
        source_plan_stage=source_plan_stage,
        index_stage=index_stage,
        policy_name=str(policy.get("name", "general")),
        policy_version=str(policy.get("version", "")),
        patch_artifact=patch_artifact,
    )


__all__ = [
    "OrchestratorValidationRuntime",
    "build_orchestrator_validation_runtime",
]
