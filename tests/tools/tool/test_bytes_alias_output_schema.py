import sys
from typing import Annotated, Any, Literal

import pytest
from mcp_types import TextContent
from pydantic import Field
from typing_extensions import TypeAliasType

from fastmcp import Client, FastMCP

Binary = TypeAliasType("Binary", bytes)
ChainedBinary = TypeAliasType("ChainedBinary", Binary)
OptionalBinary = TypeAliasType("OptionalBinary", bytes | None)
Label = TypeAliasType("Label", str)


BYTE_ANNOTATIONS = [
    pytest.param(bytes, id="plain"),
    pytest.param(Binary, id="alias"),
    pytest.param(ChainedBinary, id="chain"),
    pytest.param(Annotated[Binary, Field(description="Binary result")], id="annotated"),
    pytest.param(OptionalBinary, id="optional"),
    pytest.param(str | Binary, id="union-arm"),
]
if sys.version_info >= (3, 12):
    native: dict[str, Any] = {}
    exec(
        "type NativeBinary = bytes\n"
        "type NativeChainedBinary = NativeBinary\n"
        "type NativeOptionalBinary = bytes | None",
        native,
    )
    native_binary = native["NativeBinary"]
    BYTE_ANNOTATIONS.extend(
        [
            pytest.param(native["NativeBinary"], id="native-alias"),
            pytest.param(native["NativeChainedBinary"], id="native-chain"),
            pytest.param(
                Annotated[native_binary, Field(description="Binary result")],
                id="native-annotated",
            ),
            pytest.param(native["NativeOptionalBinary"], id="native-optional"),
            pytest.param(str | native["NativeBinary"], id="native-union-arm"),
        ]
    )


@pytest.mark.parametrize("mode", ["auto", "legacy"])
@pytest.mark.parametrize("annotation", BYTE_ANNOTATIONS)
async def test_bytes_alias_returns_content_without_output_schema(
    annotation: Any, mode: Literal["auto", "legacy"]
) -> None:
    server = FastMCP("binary-alias")

    def download() -> Any:
        return b"hello"

    download.__annotations__["return"] = annotation
    server.add_tool(download)

    async with Client(server, mode=mode) as client:
        (tool,) = await client.list_tools()
        assert tool.output_schema is None
        result = await client.call_tool("download")

    assert result.structured_content is None
    assert result.content == [TextContent(type="text", text="hello")]


async def test_serializable_alias_keeps_output_schema() -> None:
    server = FastMCP("string-alias")

    @server.tool
    def label() -> Label:
        return "hello"

    async with Client(server) as client:
        (tool,) = await client.list_tools()
        assert tool.output_schema is not None
        result = await client.call_tool("label")

    assert result.structured_content == {"result": "hello"}
    assert result.data == "hello"
