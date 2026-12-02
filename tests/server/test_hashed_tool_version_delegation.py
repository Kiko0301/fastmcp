import pytest

from fastmcp import Client, FastMCP, FastMCPApp
from fastmcp.exceptions import ToolError
from fastmcp.server.providers.addressing import hashed_backend_name
from fastmcp.server.transforms import GetToolNext, Namespace, Transform
from fastmcp.tools import Tool
from fastmcp.utilities.versions import VersionSpec

ADDRESS = hashed_backend_name("delegation", "value")


class RejectOlderApp(FastMCPApp):
    async def get_tool(
        self, name: str, version: VersionSpec | None = None
    ) -> Tool | None:
        tool = await super().get_tool(name, version)
        return None if tool is not None and tool.version == "1" else tool


class RejectOlderTransform(Transform):
    async def get_tool(
        self, name: str, call_next: GetToolNext, *, version: VersionSpec | None = None
    ) -> Tool | None:
        tool = await call_next(name, version=version)
        return None if tool is not None and tool.version == "1" else tool


@pytest.mark.parametrize("policy", ["public_lookup", "transform"])
@pytest.mark.parametrize("layout", ["direct", "wrapped", "mounted"])
async def test_pin_preserves_child_lookup_rejection(policy: str, layout: str) -> None:
    app = (
        RejectOlderApp("delegation")
        if policy == "public_lookup"
        else FastMCPApp("delegation")
    )

    def older() -> str:
        return "1"

    def latest() -> str:
        return "2"

    app.add_tool(Tool.from_function(older, name="value", version="1"))
    app.add_tool(Tool.from_function(latest, name="value", version="2"))
    if policy == "transform":
        app.add_transform(RejectOlderTransform())
    server = FastMCP("server")
    name = "value"
    if layout == "wrapped":
        server.add_provider(app.wrap_transform(Namespace("ns")))
        name = "ns_value"
    elif layout == "mounted":
        server.mount(FastMCP("child", providers=[app]), namespace="ns")
        name = "ns_value"
    else:
        server.add_provider(app)

    async with Client(server) as client:
        for target in [name, ADDRESS]:
            assert (await client.call_tool(target, {})).data == "2"
            assert (await client.call_tool(target, {}, version="2")).data == "2"
            with pytest.raises(ToolError, match="Unknown tool"):
                await client.call_tool(target, {}, version="1")


@pytest.mark.parametrize("private", [False, True])
@pytest.mark.parametrize("pin", [None, "1", "3"])
async def test_child_legacy_hash_override_keeps_matching_pins(
    monkeypatch: pytest.MonkeyPatch, private: bool, pin: str | None
) -> None:
    app = FastMCPApp("delegation")

    def value() -> str:
        return "1"

    app.add_tool(Tool.from_function(value, version="1"))
    method = "_get_tool_by_hash" if private else "get_tool_by_hash"
    original = getattr(app, method)
    calls: list[tuple[str, str]] = []

    async def legacy(tool_hash: str, tool_name: str) -> Tool | None:
        calls.append((tool_hash, tool_name))
        return await original(tool_hash, tool_name)

    monkeypatch.setattr(app, method, legacy)
    server = FastMCP("server", providers=[app])
    async with Client(server) as client:
        if pin == "3":
            with pytest.raises(ToolError, match="Unknown tool"):
                await client.call_tool(ADDRESS, {}, version=pin)
        else:
            assert (await client.call_tool(ADDRESS, {}, version=pin)).data == "1"
    assert len(calls) == 1
