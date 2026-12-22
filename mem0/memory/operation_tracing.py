"""Metadata-only spans for sync and async memory operations."""

import inspect
import time
from contextlib import contextmanager
from functools import wraps

from mem0 import runtime_tracing as tracing


@contextmanager
def memory_stage(name):
    tracer = tracing._safe(tracing.current_tracer)
    if tracer is None:
        yield None
        return
    span = tracing._safe(lambda: tracer.start_span("mem0.memory." + name))
    active = tracing._activate(span)
    started = time.perf_counter()
    error = None
    try:
        yield span
    except BaseException as exc:
        error = type(exc).__name__
        raise
    finally:
        tracing._finish(span, active, started, "raised" if error else "returned", error)


def _count(span, result):
    if isinstance(result, dict):
        result = result.get("results")
    if isinstance(result, (list, tuple)):
        span.set_attribute("mem0.result_count", len(result))


def trace_memory_operation(name):
    def decorate(function):
        if inspect.iscoroutinefunction(function):

            @wraps(function)
            async def async_wrapper(*args, **kwargs):
                with memory_stage(name) as span:
                    result = await function(*args, **kwargs)
                    if span is not None:
                        tracing._safe(lambda: _count(span, result))
                    return result

            return async_wrapper

        @wraps(function)
        def wrapper(*args, **kwargs):
            with memory_stage(name) as span:
                result = function(*args, **kwargs)
                if span is not None:
                    tracing._safe(lambda: _count(span, result))
                return result

        return wrapper

    return decorate
