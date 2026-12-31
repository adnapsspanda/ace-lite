"""Withdrawal allowlist rules for the toy service."""

ALLOWED_PHASES = ("open", "blocked")


def is_withdrawal_allowed(phase: str) -> bool:
    """Return True when a withdrawal may proceed in this phase."""
    return phase in ALLOWED_PHASES
