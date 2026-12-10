from __future__ import annotations

import logging
from typing import Any

from ace_lite.pipeline.types import StageEvent

logger = logging.getLogger(__name__)

DEFAULT_PLUGIN_FAILURE_THRESHOLD = 3

PluginFailureRecord = dict[str, Any]


class HookBus:
    """Plugin hook registry with per-plugin failure isolation.

    Design contract (plugin_api = 1):

    - A failing hook never propagates out of ``dispatch_before`` / ``dispatch_after``.
      The failure is recorded, the plugin is skipped for the rest of the run once it
      crosses ``failure_threshold`` consecutive failures, and the pipeline continues.
    - Successful dispatch returns exactly what it returned before this isolation
      existed, so payload contracts and existing plugins are unaffected.
    - Failures are collected in ``self.failures``; the plugin runtime drains them
      into ``ctx.state["_plugin_failures"]`` for observability.
    """

    def __init__(self, *, failure_threshold: int = DEFAULT_PLUGIN_FAILURE_THRESHOLD) -> None:
        self._before: list[tuple[str, Any]] = []
        self._after: list[tuple[str, Any]] = []
        self._failure_threshold = max(1, int(failure_threshold))
        self._consecutive_failures: dict[str, int] = {}
        self._disabled: set[str] = set()
        self.failures: list[PluginFailureRecord] = []

    @property
    def failure_threshold(self) -> int:
        return self._failure_threshold

    def register_before(self, plugin_name: str, hook: Any) -> None:
        self._before.append((plugin_name, hook))

    def register_after(self, plugin_name: str, hook: Any) -> None:
        self._after.append((plugin_name, hook))

    def is_disabled(self, plugin_name: str) -> bool:
        return str(plugin_name) in self._disabled

    def disabled_plugins(self) -> list[str]:
        return sorted(self._disabled)

    def drain_failures(self) -> list[PluginFailureRecord]:
        """Return recorded failures and reset the buffer."""
        drained = list(self.failures)
        self.failures.clear()
        return drained

    def dispatch_before(self, event: StageEvent) -> list[str]:
        fired: list[str] = []
        for plugin_name, hook in self._before:
            if self.is_disabled(plugin_name):
                continue
            outcome = self._invoke_safely(plugin_name, hook, event, when="before")
            if outcome is _FAILED:
                continue
            try:
                triggered = bool(outcome)
            except Exception as exc:  # pragma: no cover - truthiness of plugin return
                self._record_failure(plugin_name, event, when="before", exc=exc)
                continue
            if triggered:
                fired.append(plugin_name)
        return fired

    def dispatch_after(
        self, event: StageEvent
    ) -> tuple[list[dict[str, Any]], list[str]]:
        contributions: list[dict[str, Any]] = []
        fired: list[str] = []
        for plugin_name, hook in self._after:
            if self.is_disabled(plugin_name):
                continue
            result = self._invoke_safely(plugin_name, hook, event, when="after")
            if result is _FAILED:
                continue
            try:
                if not result:
                    continue
                normalized = _normalize_after_result(plugin_name=plugin_name, result=result)
            except Exception as exc:
                self._record_failure(plugin_name, event, when="after", exc=exc)
                continue
            fired.append(plugin_name)
            contributions.extend(normalized)
        return contributions, fired

    # ------------------------------------------------------------------
    # isolation internals
    # ------------------------------------------------------------------

    def _invoke_safely(
        self, plugin_name: str, hook: Any, event: StageEvent, *, when: str
    ) -> Any:
        try:
            return hook(event)
        except Exception as exc:
            self._record_failure(plugin_name, event, when=when, exc=exc)
            return _FAILED

    def _record_failure(
        self, plugin_name: str, event: StageEvent, *, when: str, exc: BaseException
    ) -> None:
        name = str(plugin_name)
        count = int(self._consecutive_failures.get(name, 0) or 0) + 1
        self._consecutive_failures[name] = count
        newly_disabled = False
        if count >= self._failure_threshold and name not in self._disabled:
            self._disabled.add(name)
            newly_disabled = True
        record: PluginFailureRecord = {
            "plugin": name,
            "stage": str(getattr(event, "stage", "") or ""),
            "when": when,
            "error_type": exc.__class__.__name__,
            "error": _short_error(exc),
            "consecutive_failures": count,
            "failure_threshold": self._failure_threshold,
            "disabled": name in self._disabled,
            "newly_disabled": newly_disabled,
        }
        self.failures.append(record)
        logger.warning(
            "plugin.hook.failure",
            extra={
                "plugin": name,
                "stage": record["stage"],
                "when": when,
                "error_type": record["error_type"],
                "consecutive_failures": count,
                "disabled": record["disabled"],
            },
        )


class _FailedSentinel:
    __slots__ = ()

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return "<hook-failed>"


_FAILED = _FailedSentinel()


def _short_error(exc: BaseException, *, max_len: int = 240) -> str:
    raw = str(exc).strip() or exc.__class__.__name__
    collapsed = " ".join(raw.split())
    if len(collapsed) > max_len:
        return collapsed[:max_len].rstrip() + "..."
    return collapsed


def _normalize_after_result(*, plugin_name: str, result: Any) -> list[dict[str, Any]]:
    if result is None or result is False:
        return []

    if isinstance(result, list):
        return _from_list(plugin_name=plugin_name, values=result)

    if isinstance(result, dict):
        if "slot" in result and "value" in result:
            contribution = _make_contribution(plugin_name=plugin_name, value=result)
            return [contribution] if contribution is not None else []

        slots = result.get("slots")
        if isinstance(slots, dict):
            return [
                {
                    "plugin": plugin_name,
                    "slot": str(slot),
                    "value": value,
                    "mode": "set",
                }
                for slot, value in slots.items()
                if str(slot).strip()
            ]
        if isinstance(slots, list):
            return _from_list(plugin_name=plugin_name, values=slots)

        flattened: list[dict[str, Any]] = []
        _flatten_dict_to_slots(
            plugin_name=plugin_name, source=result, prefix="", output=flattened
        )
        return flattened

    return []


def _from_list(*, plugin_name: str, values: list[Any]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for item in values:
        contribution = _make_contribution(plugin_name=plugin_name, value=item)
        if contribution is None:
            continue
        normalized.append(contribution)
    return normalized


def _make_contribution(*, plugin_name: str, value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None

    slot = str(value.get("slot", "")).strip()
    if not slot:
        return None

    mode = str(value.get("mode", "set")).strip().lower()
    if mode not in {"set", "append"}:
        mode = "set"

    contribution: dict[str, Any] = {
        "plugin": plugin_name,
        "slot": slot,
        "value": value.get("value"),
        "mode": mode,
    }
    source = str(value.get("source", "")).strip()
    if source:
        contribution["source"] = source
    return contribution


def _flatten_dict_to_slots(
    *,
    plugin_name: str,
    source: dict[str, Any],
    prefix: str,
    output: list[dict[str, Any]],
) -> None:
    for key, value in source.items():
        name = str(key).strip()
        if not name:
            continue
        slot = f"{prefix}.{name}" if prefix else name
        if isinstance(value, dict):
            _flatten_dict_to_slots(
                plugin_name=plugin_name, source=value, prefix=slot, output=output
            )
            continue
        output.append(
            {
                "plugin": plugin_name,
                "slot": slot,
                "value": value,
                "mode": "set",
            }
        )


__all__ = [
    "DEFAULT_PLUGIN_FAILURE_THRESHOLD",
    "HookBus",
    "PluginFailureRecord",
]
