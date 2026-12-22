import json
from unittest.mock import Mock

import pytest

pytest.importorskip("opentelemetry.sdk")
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider

from mem0.runtime_signals import RuntimeSignals


def test_signal_dimensions_and_correlation():
    reader = InMemoryMetricReader()
    meter = MeterProvider(metric_readers=[reader])
    logs = Mock(), Mock()
    provider = TracerProvider()
    provider.add_span_processor(RuntimeSignals(meter, logs))
    tracer = provider.get_tracer("test")
    try:
        with tracer.start_as_current_span("mem0.http") as root:
            root.set_attribute("mem0.source", "private-agent")
            root.set_attribute("http.response.status_code", 422)
            root.set_attribute("http.route", "/search")
            root.set_attribute("raw", "private-content")
            for outcome, count in (("returned", 0), ("returned", 3), ("raised", 0)):
                with tracer.start_as_current_span("mem0.memory.search") as span:
                    span.set_attribute("mem0.outcome", outcome)
                    span.set_attribute("mem0.result_count", count)
            with tracer.start_as_current_span("mem0.memory.vector.search"):
                pass
            with tracer.start_as_current_span("mem0.embedding.embed") as span:
                span.set_attribute("mem0.provider.role", "embedding")
                span.set_attribute("langfuse.observation.usage_details", '{"input":9,"total":9,"input_cached":3}')
        data = reader.get_metrics_data()
        metrics = {m.name: m.data.data_points for m in data.resource_metrics[0].scope_metrics[0].metrics}
        assert sorted(p.value for p in metrics["mem0.searches"]) == [1, 1]
        assert sum(p.value for p in metrics["mem0.operations"]) == 3
        assert metrics["mem0.operation.duration"][0].count == 3
        assert metrics["mem0.stage.duration"][0].count == 1
        assert [p.value for p in metrics["mem0.tokens"]] == [9]
        assert metrics["mem0.http.requests"][0].attributes == {"source": "other", "status_class": "4xx"}
        record = logs[1].emit.call_args.args[0]
        assert json.loads(record.msg)["trace_id"] == format(root.get_span_context().trace_id, "032x")
        assert "private" not in data.to_json() + record.msg
    finally:
        provider.shutdown()


def test_successful_health_probes_do_not_inflate_usage():
    signals = RuntimeSignals(logs=(Mock(), Mock()))
    attrs = {"http.request.method": "GET", "http.route": "/configure", "http.response.status_code": 200}
    signals._http(Mock(), attrs, 0.1)
    signals.logs[1].emit.assert_not_called()
