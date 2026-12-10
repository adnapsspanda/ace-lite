from __future__ import annotations

from ace_lite.pipeline.hooks import HookBus
from ace_lite.pipeline.types import StageContext, StageEvent


def _event() -> StageEvent:
    ctx = StageContext(query="q", repo="r", root="/tmp", state={})
    return StageEvent(stage="source_plan", when="after", context=ctx, payload={})


def _explode(event: StageEvent) -> dict[str, object]:
    raise RuntimeError("third-party plugin exploded")


def test_after_hook_exception_does_not_propagate() -> None:
    bus = HookBus()
    bus.register_after("bad", _explode)
    bus.register_after("good", lambda event: {"a": 1})

    contributions, fired = bus.dispatch_after(_event())

    assert fired == ["good"]
    assert contributions == [
        {"plugin": "good", "slot": "a", "value": 1, "mode": "set"}
    ]


def test_before_hook_exception_does_not_propagate() -> None:
    bus = HookBus()

    def explode_before(event: StageEvent) -> bool:
        raise ValueError("nope")

    bus.register_before("bad", explode_before)
    bus.register_before("good", lambda event: True)

    assert bus.dispatch_before(_event()) == ["good"]


def test_hook_failures_are_recorded_with_stage_and_when() -> None:
    bus = HookBus()
    bus.register_after("bad", _explode)

    bus.dispatch_after(_event())
    drained = bus.drain_failures()

    assert len(drained) == 1
    record = drained[0]
    assert record["plugin"] == "bad"
    assert record["stage"] == "source_plan"
    assert record["when"] == "after"
    assert record["error_type"] == "RuntimeError"
    assert record["consecutive_failures"] == 1
    assert record["disabled"] is False
    assert record["failure_threshold"] == 3
    # draining resets the buffer
    assert bus.drain_failures() == []


def test_plugin_is_disabled_after_failure_threshold() -> None:
    bus = HookBus(failure_threshold=2)
    bus.register_after("bad", _explode)

    for _ in range(3):
        bus.dispatch_after(_event())

    drained = bus.drain_failures()
    assert [record["consecutive_failures"] for record in drained] == [1, 2]
    assert drained[-1]["disabled"] is True
    assert drained[-1]["newly_disabled"] is True
    assert bus.is_disabled("bad") is True
    assert bus.disabled_plugins() == ["bad"]


def test_disabled_plugin_is_not_invoked_again() -> None:
    calls: list[str] = []

    def counting_explode(event: StageEvent) -> dict[str, object]:
        calls.append("called")
        raise RuntimeError("boom")

    bus = HookBus(failure_threshold=1)
    bus.register_after("bad", counting_explode)

    bus.dispatch_after(_event())
    bus.dispatch_after(_event())

    assert calls == ["called"]
    assert bus.is_disabled("bad") is True


def test_normalizer_exception_is_isolated() -> None:
    """A plugin returning an object that breaks normalization must not crash the run."""

    class Hostile:
        def __bool__(self) -> bool:
            raise RuntimeError("hostile truthiness")

    bus = HookBus()
    bus.register_after("hostile", lambda event: Hostile())

    contributions, fired = bus.dispatch_after(_event())

    assert contributions == []
    assert fired == []
    assert len(bus.drain_failures()) == 1


def test_successful_path_matches_pre_isolation_contract() -> None:
    """Regression guard: isolation must not change the happy-path return values."""
    bus = HookBus()

    bus.register_before("p1", lambda event: event.stage == "source_plan")
    bus.register_before("p2", lambda event: False)
    bus.register_after("p1", lambda event: {"a": 1})
    bus.register_after("p2", lambda event: None)

    event = _event()
    assert bus.dispatch_before(event) == ["p1"]
    contributions, fired_after = bus.dispatch_after(event)
    assert fired_after == ["p1"]
    assert contributions == [
        {"plugin": "p1", "slot": "a", "value": 1, "mode": "set"}
    ]
    assert bus.drain_failures() == []
