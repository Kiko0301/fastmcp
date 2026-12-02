"""Identity-addressed app calls honor pins regardless of registration order."""

from collections.abc import Sequence

import pytest
from hypothesis import given
from hypothesis import strategies as st

from fastmcp import Client, FastMCP, FastMCPApp
from fastmcp.exceptions import ToolError
from fastmcp.server.providers.addressing import hashed_backend_name
from fastmcp.server.transforms import GetToolNext, Transform
from fastmcp.tools import Tool
from fastmcp.utilities.versions import VersionSpec


class RejectVersion(Transform):
    def __init__(self, rejected: str | None) -> None:
        self.rejected = rejected

    async def get_tool(
        self, name: str, call_next: GetToolNext, *, version: VersionSpec | None = None
    ) -> Tool | None:
        tool = await call_next(name, version=version)
        return None if tool is not None and tool.version == self.rejected else tool


@given(
    order=st.permutations(("1", "2", "3")),
    pin=st.sampled_from(
        [
            (None, "3"),
            ("1", "1"),
            ("v1.0", "1"),
            ("2", "2"),
            ("3", "3"),
            ("missing", None),
        ]
    ),
    namespace=st.sampled_from(["", "ns", "nested_name"]),
    rejected=st.sampled_from([None, "1", "2", "3"]),
)
async def test_hashed_version_selection(
    order: Sequence[str],
    pin: tuple[str | None, str | None],
    namespace: str,
    rejected: str | None,
) -> None:
    app = FastMCPApp("property")

    def add(version: str) -> None:
        def value() -> str:
            return version

        app.add_tool(Tool.from_function(value, version=version))

    for version in order:
        add(version)
    app.add_transform(RejectVersion(rejected))
    server = FastMCP("property")
    server.add_provider(app, namespace=namespace)
    requested, expected = pin
    async with Client(server) as client:
        if expected is None or expected == rejected:
            with pytest.raises(ToolError, match="Unknown tool"):
                await client.call_tool(
                    hashed_backend_name("property", "value"), {}, version=requested
                )
        else:
            result = await client.call_tool(
                hashed_backend_name("property", "value"), {}, version=requested
            )
            assert result.data == expected
