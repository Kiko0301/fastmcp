import pytest

from fastmcp import Client, FastMCP, FastMCPApp
from fastmcp.exceptions import ToolError
from fastmcp.server.auth import restrict_tag
from fastmcp.server.middleware import AuthMiddleware
from fastmcp.server.providers.addressing import hashed_backend_name
from fastmcp.tools import Tool

ADDRESS = hashed_backend_name("versions", "value")


def make_server(restricted_version: str, calls: list[str]) -> FastMCP:
    app = FastMCPApp("versions")

    def add(version: str) -> None:
        def value() -> str:
            calls.append(version)
            return version

        app.add_tool(
            Tool.from_function(
                value,
                version=version,
                tags={"admin"} if version == restricted_version else set(),
            )
        )

    for version in ("1", "2"):
        add(version)
    return FastMCP(
        "server",
        providers=[app],
        middleware=[AuthMiddleware(auth=restrict_tag("admin", scopes=["admin"]))],
    )


@pytest.mark.parametrize("address", ["value", ADDRESS], ids=["named", "hashed"])
@pytest.mark.parametrize("restricted_version", ["1", "2"])
@pytest.mark.parametrize("version", [None, "1", "2"])
async def test_middleware_authorizes_the_version_that_executes(
    address: str, restricted_version: str, version: str | None
) -> None:
    calls: list[str] = []
    server = make_server(restricted_version, calls)
    selected = version or "2"

    async with Client(server) as client:
        if selected == restricted_version:
            with pytest.raises(ToolError, match="Authorization failed"):
                await client.call_tool(address, {}, version=version)
            assert calls == []
        else:
            result = await client.call_tool(address, {}, version=version)
            assert result.data == selected
            assert calls == [selected]


@pytest.mark.parametrize("version", [None, "2"])
async def test_middleware_preserves_legacy_two_argument_hash_lookup(
    version: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    server = make_server("1", calls)
    original = server.get_tool_by_hash
    lookups: list[tuple[str, str]] = []

    async def legacy(tool_hash: str, tool_name: str) -> Tool | None:
        lookups.append((tool_hash, tool_name))
        return await original(tool_hash, tool_name)

    monkeypatch.setattr(server, "get_tool_by_hash", legacy)
    async with Client(server) as client:
        result = await client.call_tool(ADDRESS, {}, version=version)

    assert result.data == "2"
    assert calls == ["2"]
    assert len(lookups) == 2
