import json
from typing import Any, Literal

import pytest

from fastmcp import Client, FastMCP
from fastmcp.tools import Tool
from fastmcp.tools.tool_transform import ToolTransformConfig


@pytest.mark.parametrize("factory", ["direct", "config", "json-config"])
@pytest.mark.parametrize(
    ("override", "expected"),
    [
        ({}, {"internal"}),
        ({"tags": None}, {"internal"}),
        ({"tags": set()}, set()),
        ({"tags": {"public"}}, {"public"}),
    ],
    ids=["omitted", "none", "empty", "replacement"],
)
async def test_transformed_tags_override(
    factory: Literal["direct", "config", "json-config"],
    override: dict[str, Any],
    expected: set[str],
) -> None:
    def greet() -> str:
        return "hello"

    parent = Tool.from_function(greet, tags={"internal"})
    if factory == "direct":
        transformed = Tool.from_tool(parent, name="copy", **override)
    elif factory == "config":
        transformed = ToolTransformConfig(name="copy", **override).apply(parent)
    else:
        config_json = json.dumps({"name": "copy", **override}, default=list)
        transformed = ToolTransformConfig.model_validate_json(config_json).apply(parent)

    assert transformed.tags == expected
    assert parent.tags == {"internal"}

    server = FastMCP("tag-overrides")
    server.add_tool(parent)
    server.add_tool(transformed)
    async with Client(server) as client:
        listed = {tool.name: tool for tool in await client.list_tools()}
        meta = listed["copy"].meta or {}
        assert set(meta.get("fastmcp", {}).get("tags", [])) == expected
        assert (await client.call_tool("copy")).data == "hello"

        server.disable(tags={"internal"})
        names = {tool.name for tool in await client.list_tools()}
        assert names == (set() if "internal" in expected else {"copy"})
        if names:
            assert (await client.call_tool("copy")).data == "hello"

    transformed.tags.add("another")
    assert parent.tags == {"internal"}


@pytest.mark.parametrize("tags", [[], (), ["public"], ("public",)])
def test_config_coerces_tag_collections(tags: list[str] | tuple[str, ...]) -> None:
    assert ToolTransformConfig.model_validate({"tags": tags}).tags == set(tags)
