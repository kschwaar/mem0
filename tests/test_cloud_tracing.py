import asyncio

import pytest

import mem0.runtime_tracing as runtime
from mem0.memory.operation_tracing import trace_memory_operation


@pytest.mark.parametrize("dual", [True, False])
def test_local_exporter_isolates_headers(monkeypatch, dual):
    from opentelemetry.exporter.otlp.proto.http import trace_exporter

    exporters = []
    real = trace_exporter.OTLPSpanExporter

    def capture(**kwargs):
        exporter = real(**kwargs)
        exporters.append(exporter)
        return exporter

    monkeypatch.setattr(trace_exporter, "OTLPSpanExporter", capture)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_HEADERS", "Authorization=private")
    monkeypatch.setattr(runtime, "instrument_sdk_calls", lambda: None)
    endpoint = "http://host.docker.internal:14319/v1/traces"
    env = {"MEM0_RUNTIME_TRACING": "true", "MEM0_OTLP_TRACES_ENDPOINT": endpoint}
    if dual:
        env.update(LANGFUSE_PUBLIC_KEY="public", LANGFUSE_SECRET_KEY="secret")
    configured = runtime.configure_tracing(env)
    try:
        assert len(exporters) == 1 + dual
        assert exporters[-1]._endpoint == endpoint
        assert "Authorization" not in exporters[-1]._session.headers
        if dual:
            assert exporters[0]._session.headers["Authorization"].startswith("Basic ")
    finally:
        runtime.flush_tracing(configured)


@pytest.mark.parametrize(
    "target",
    [
        "https://example.org/v1/traces",
        "http://user@localhost/v1/traces",
        "http://localhost/v1/traces?secret=x",
        "http://localhost:1234/other",
    ],
)
def test_remote_or_unsafe_endpoint_rejected(target):
    with pytest.raises(ValueError, match="local OTLP"):
        runtime.configure_tracing({"MEM0_RUNTIME_TRACING": "true", "MEM0_OTLP_TRACES_ENDPOINT": target})


def test_operation_tree_and_privacy(monkeypatch):
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )

    provider = TracerProvider()
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(runtime, "current_tracer", lambda: provider.get_tracer("test"))

    @trace_memory_operation("search.vector_store")
    def stage(fail):
        if fail:
            raise ValueError("private-query")
        return ["private-memory"]

    @trace_memory_operation("search")
    async def search(fail):
        return {"results": stage(fail)}

    try:
        assert asyncio.run(search(False)) == {"results": ["private-memory"]}
        with pytest.raises(ValueError, match="private-query"):
            asyncio.run(search(True))
        child, parent, failed, root = exporter.get_finished_spans()
        assert child.parent.span_id == parent.context.span_id
        assert parent.attributes["mem0.result_count"] == 1
        assert failed.attributes["mem0.error_type"] == "ValueError"
        assert root.status.status_code.name == "ERROR"
        for span in exporter.get_finished_spans():
            assert not span.events
            assert "private" not in span.to_json()
    finally:
        provider.shutdown()


def test_graph_inputs_are_not_memory_results(monkeypatch):
    from unittest.mock import Mock

    from mem0.memory.main import Memory

    span = Mock()
    tracer = Mock()
    tracer.start_span.return_value = span
    monkeypatch.setattr(runtime, "current_tracer", lambda: tracer)
    memory = Mock(_relationship_graph_search=None)
    assert Memory._relationship_graph_inputs(memory, [], {}, []) == ({}, {}, 0.0)
    span.end.assert_called_once()
    assert "mem0.result_count" not in [call.args[0] for call in span.set_attribute.call_args_list]
