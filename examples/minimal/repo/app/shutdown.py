"""Shutdown middleware for the toy service."""

from app.allowlist import is_withdrawal_allowed


def handle_withdraw(phase: str) -> str:
    if not is_withdrawal_allowed(phase):
        return "withdraw rejected: phase not allowlisted"
    return "withdraw accepted"
