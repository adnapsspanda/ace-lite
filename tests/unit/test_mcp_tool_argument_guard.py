"""Undeclared tool arguments must fail loudly instead of being silently dropped.

The motivating bug: ``ace_plan_quick`` takes ``top_k_files``. Passing ``top_k``
produced a successful response with the default 8 results -- FastMCP's pydantic
argument model simply ignored the extra key. The caller reasonably concluded the
parameter was broken and went looking for a bug that did not exist.

A silent wrong answer is worse than an error, so these tests pin three things:
the typo is rejected, the rejection says what to type instead, and legitimate
calls are untouched.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from ace_lite.mcp_server.config import AceLiteMcpConfig
from ace_lite.mcp_server.server import build_mcp_server


@pytest.fixture()
def server(tmp_path: Path):
    (tmp_path / "a.py").write_text("def sample() -> int:\n    return 1\n", encoding="utf-8")
    return build_mcp_server(config=AceLiteMcpConfig.from_env(default_root=tmp_path))


def test_unknown_argument_is_rejected(server) -> None:
    with pytest.raises(Exception) as excinfo:
        asyncio.run(server.call_tool("ace_plan_quick", {"query": "sample", "bogus": 1}))

    message = str(excinfo.value)
    assert "bogus" in message
    assert "ace_plan_quick" in message


def test_top_k_suggests_top_k_files(server) -> None:
    """The exact documented pitfall: top_k must not be silently accepted."""

    with pytest.raises(Exception) as excinfo:
        asyncio.run(server.call_tool("ace_plan_quick", {"query": "sample", "top_k": 3}))

    message = str(excinfo.value)
    assert "top_k" in message
    assert "top_k_files" in message, f"suggestion missing from: {message}"


def test_declared_parameters_still_work(server) -> None:
    result = asyncio.run(
        server.call_tool("ace_plan_quick", {"query": "sample", "top_k_files": 3})
    )
    assert result  # a non-empty MCP content tuple


def test_tool_without_arguments_is_unaffected(server) -> None:
    assert asyncio.run(server.call_tool("ace_health", {}))


def test_every_registered_tool_rejects_an_unknown_argument(server) -> None:
    """The guard must be installed for all tools, not just the one we tested."""

    tools = asyncio.run(server.list_tools())
    assert tools

    for tool in tools:
        with pytest.raises(Exception) as excinfo:
            asyncio.run(server.call_tool(tool.name, {"__definitely_not_a_parameter__": 1}))
        assert "__definitely_not_a_parameter__" in str(excinfo.value), tool.name