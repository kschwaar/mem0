"""Optional OTLP metrics and HTTP summaries derived from owned runtime spans."""

import json
import logging

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanProcessor

_STAGES = frozenset(
    "add.extract vector.search vector.keyword vector.insert history.batch history.write search.rerank "
    "search.entity_boosts persist.create persist.update persist.delete persist.entities".split()
)
_BUCKETS = (0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 60, 120)
_HEADERS = {"Content-Type": "application/x-protobuf"}


def _metrics(base, resource):
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import (
        OTLPMetricExporter,
    )
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.metrics.view import ExplicitBucketHistogramAggregation, View

    exporter = OTLPMetricExporter(endpoint=base + "/metrics", headers=_HEADERS.copy(), timeout=5)
    reader = PeriodicExportingMetricReader(exporter, export_interval_millis=15000, export_timeout_millis=5000)
    view = View(instrument_name="mem0.*.duration", aggregation=ExplicitBucketHistogramAggregation(_BUCKETS))
    return MeterProvider(resource=resource, metric_readers=[reader], views=[view], shutdown_on_exit=False)


def _logs(base, resource):
    from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
    from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
    from opentelemetry.sdk._logs.export import BatchLogRecordProcessor

    exporter = OTLPLogExporter(endpoint=base + "/logs", headers=_HEADERS.copy(), timeout=5)
    provider = LoggerProvider(resource=resource, shutdown_on_exit=False)
    provider.add_log_record_processor(BatchLogRecordProcessor(exporter, schedule_delay_millis=1000))
    return provider, LoggingHandler(logger_provider=provider)


class RuntimeSignals(SpanProcessor):
    """Process only fixed Mem0 events. Never attach to the application's root logger."""

    def __init__(self, metrics=None, logs=None):
        self.metrics = metrics
        self.logs = logs
        if metrics:
            meter = metrics.get_meter("mem0.runtime")
            self.operations = meter.create_counter("mem0.operations")
            self.searches = meter.create_counter("mem0.searches")
            self.tokens = meter.create_counter("mem0.tokens")
            self.requests = meter.create_counter("mem0.http.requests")
            self.duration = meter.create_histogram("mem0.operation.duration", unit="s")
            self.stage = meter.create_histogram("mem0.stage.duration", unit="s")
            # Establish a baseline for sparse counters before the first user operation.
            for operation in ("add", "search"):
                for outcome in ("returned", "raised"):
                    self.operations.add(0, {"operation": operation, "outcome": outcome})
            for result in ("hit", "empty"):
                self.searches.add(0, {"result": result})

    def on_end(self, span):
        try:
            attrs = span.attributes or {}
            seconds = (span.end_time - span.start_time) / 1e9
            if span.name == "mem0.http":
                self._http(span, attrs, seconds)
            elif self.metrics:
                self._record(span.name, attrs, seconds)
        except Exception:
            logging.getLogger(__name__).warning("Skipped invalid Mem0 observability event")

    def _record(self, name, attrs, seconds):
        operation = name.removeprefix("mem0.memory.")
        if operation in ("add", "search"):
            outcome = attrs.get("mem0.outcome")
            if outcome not in ("returned", "raised"):
                return
            self.operations.add(1, {"operation": operation, "outcome": outcome})
            self.duration.record(seconds, {"operation": operation})
            count = attrs.get("mem0.result_count")
            if operation == "search" and outcome == "returned" and type(count) is int:
                self.searches.add(1, {"result": "hit" if count else "empty"})
        elif operation in _STAGES:
            self.stage.record(seconds, {"stage": operation})
        role = attrs.get("mem0.provider.role")
        if role in ("llm", "embedding", "reranker"):
            usage = json.loads(attrs.get("langfuse.observation.usage_details", "{}"))
            for direction in ("input", "output"):
                value = usage.get(direction)
                if type(value) is int and value >= 0:
                    self.tokens.add(value, {"role": role, "direction": direction})

    def _http(self, span, attrs, seconds):
        status = attrs.get("http.response.status_code")
        if type(status) is not int or not 100 <= status < 600:
            return
        # The pilot probes GET /configure every ten seconds. Retain failed probes.
        if (
            status < 400
            and attrs.get("http.request.method") == "GET"
            and attrs.get("http.route") in {"/configure", "/api/health"}
        ):
            return
        source = attrs.get("mem0.source", "unknown")
        if source not in ("codex", "claude-code", "cursor", "openclaw", "unknown"):
            source = "other"
        if self.metrics:
            self.requests.add(1, {"source": source, "status_class": f"{status // 100}xx"})
        if self.logs:
            from opentelemetry.trace import NonRecordingSpan, use_span

            data = {
                "event": "mem0.http",
                "source": source,
                "status": status,
                "route": attrs.get("http.route", "unresolved"),
                "duration_ms": round(seconds * 1000, 2),
                "request_id": attrs.get("mem0.request_id"),
                "trace_id": format(span.context.trace_id, "032x"),
            }
            level = logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
            record = logging.LogRecord("mem0.http", level, "", 0, json.dumps(data), (), None)
            with use_span(NonRecordingSpan(span.context)):
                self.logs[1].emit(record)

    def force_flush(self, timeout_millis=30000):
        ok = True
        for provider in (self.metrics, self.logs and self.logs[0]):
            if provider:
                ok = provider.force_flush(timeout_millis=timeout_millis) and ok
        return ok

    def shutdown(self):
        for provider in (self.metrics, self.logs and self.logs[0]):
            if provider:
                provider.shutdown()


def configure_signals(endpoint, env):
    base = endpoint.rsplit("/", 1)[0]
    instance = env.get("MEM0_OTLP_INSTANCE", "local")
    if instance not in ("local", "development", "pilot", "validation"):
        raise ValueError("Unknown MEM0_OTLP_INSTANCE")
    resource = Resource({"service.name": "mem0-python-sdk", "service.instance.id": instance})
    metrics = _metrics(base, resource) if env.get("MEM0_OTLP_METRICS") == "true" else None
    logs = _logs(base, resource) if env.get("MEM0_OTLP_HTTP_LOGS") == "true" else None
    return RuntimeSignals(metrics, logs)
