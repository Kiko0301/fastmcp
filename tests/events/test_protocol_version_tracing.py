import pytest
from fastmcp_events._constants import FORBIDDEN
from mcp.shared.exceptions import MCPError
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind
from pydantic import BaseModel

from fastmcp import Client, FastMCP
from fastmcp_events import (
    EventBatch,
    EventPoll,
    EventsClientExtension,
    EventsExtension,
    WebhookDelivery,
    list_events,
    new_webhook_secret,
    poll_events_mcp,
    subscribe_webhook,
    unsubscribe_webhook,
)


class Tick(BaseModel):
    pass


async def test_events_spans_report_negotiated_protocol_version(
    trace_exporter: InMemorySpanExporter,
) -> None:
    server = FastMCP("events")
    events = EventsExtension(webhooks=WebhookDelivery(sender=False))
    server.add_extension(events)
    events.event("tick")(Tick)

    @events.reader(Tick)
    def read_tick(poll: EventPoll) -> EventBatch:
        return EventBatch(cursor="0")

    async with Client(server, extensions=[EventsClientExtension()]) as client:
        protocol_version = client.protocol_version
        assert isinstance(protocol_version, str)
        await list_events(client)
        await poll_events_mcp(client, "tick")
        with pytest.raises(MCPError) as subscribe_error:
            await subscribe_webhook(
                client,
                "tick",
                url="https://example.com/events",
                secret=new_webhook_secret(),
            )
        assert subscribe_error.value.error.code == FORBIDDEN
        with pytest.raises(MCPError) as unsubscribe_error:
            await unsubscribe_webhook(client, "tick", url="https://example.com/events")
        assert unsubscribe_error.value.error.code == FORBIDDEN

    spans = [
        span
        for span in trace_exporter.get_finished_spans()
        if span.kind == SpanKind.CLIENT
        and span.attributes is not None
        and "fastmcp.component.key" in span.attributes
    ]
    assert {
        span.attributes["mcp.method.name"] for span in spans if span.attributes
    } == {
        "events/list",
        "events/poll",
        "events/subscribe",
        "events/unsubscribe",
    }
    for span in spans:
        assert span.attributes is not None
        assert span.attributes["mcp.protocol.version"] == protocol_version
