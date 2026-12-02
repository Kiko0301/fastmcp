"""Client OpenTelemetry tracing for the task management wire calls.

Task submission and the `tasks/get`/`update`/`cancel` polling requests each get
a FastMCP client span and propagate trace context, so a tasked call is traced
end to end the same way a synchronous one is — its server spans nest under the
client spans rather than starting fresh trace roots.
"""

from __future__ import annotations

import pytest
from fastmcp_tasks.client import _send_cancel, _send_get, _send_update
from mcp.shared.exceptions import MCPError
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind

from fastmcp import Client, FastMCP
from fastmcp_tasks import TasksExtension, call_tool_task


@pytest.mark.parametrize("explicit_task", [False, True])
async def test_tasked_call_creates_client_spans(
    trace_exporter: InMemorySpanExporter, explicit_task: bool
) -> None:
    mcp = FastMCP("traced-tasks")
    mcp.add_extension(TasksExtension())

    @mcp.tool(task=True)
    async def double(n: int) -> int:
        return n * 2

    async with Client(mcp, mode="auto") as client:
        protocol_version = client.protocol_version
        assert isinstance(protocol_version, str)
        if explicit_task:
            task = await call_tool_task(client, "double", {"n": 21})
            result = await task.result()
        else:
            result = await client.call_tool("double", {"n": 21})
        assert result.data == 42

    spans = [
        span
        for span in trace_exporter.get_finished_spans()
        if span.kind == SpanKind.CLIENT
        and span.attributes is not None
        and "fastmcp.component.key" in span.attributes
    ]
    assert {
        span.attributes["mcp.method.name"] for span in spans if span.attributes
    } == {"tools/call", "tasks/get"}
    for span in spans:
        assert span.attributes is not None
        assert span.attributes["mcp.protocol.version"] == protocol_version


@pytest.mark.parametrize("method", ["tasks/get", "tasks/update", "tasks/cancel"])
async def test_task_management_spans_report_protocol_version(
    method: str, trace_exporter: InMemorySpanExporter
) -> None:
    server = FastMCP("task-management-tracing")
    server.add_extension(TasksExtension())

    async with Client(server) as client:
        protocol_version = client.protocol_version
        assert isinstance(protocol_version, str)
        with pytest.raises(MCPError, match="not found"):
            if method == "tasks/get":
                await _send_get(client.session, "unknown-task")
            elif method == "tasks/update":
                await _send_update(client.session, "unknown-task", {})
            else:
                await _send_cancel(client.session, "unknown-task")

    (span,) = [
        span
        for span in trace_exporter.get_finished_spans()
        if span.kind == SpanKind.CLIENT
        and span.attributes is not None
        and "fastmcp.component.key" in span.attributes
        and span.name == method
    ]
    assert span.attributes is not None
    assert span.attributes["mcp.protocol.version"] == protocol_version
