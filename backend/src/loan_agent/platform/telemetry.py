"""Request metrics of the agent, recorded with OpenTelemetry and served in Prometheus's text format
for the metrics stack's Prometheus to fetch (docs/metrics.md).

- instrument(): records every request but the probes, per route template, method and status
- serve_metrics(): serves the numbers on a port of their own; the app's port is public through
  CloudFront, so the numbers never share it

The numbers live in this process's memory until Prometheus fetches them; a restart starts them
again from zero, which Prometheus's rate functions read as a counter reset.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache

from fastapi import FastAPI
from opentelemetry.exporter.prometheus import PrometheusMetricReader
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from prometheus_client import start_http_server

# The exposition name of OpenTelemetry's http.server.request.duration, in seconds.
REQUEST_DURATION = "http_server_request_duration_seconds"
# Matched against each request's URL; the probes run every few seconds and would swamp the counts.
_UNRECORDED_URLS = "/health$,/ready$"


@cache
def _meter_provider() -> MeterProvider:
    """One per process: the reader registers its collector in prometheus_client's registry, which
    refuses a second one, and the tests build many apps in one process."""
    return MeterProvider(metric_readers=[PrometheusMetricReader()])


def instrument(app: FastAPI) -> None:
    # The stable HTTP names: http.server.request.duration in seconds, labelled http.route.
    os.environ["OTEL_SEMCONV_STABILITY_OPT_IN"] = "http"
    FastAPIInstrumentor.instrument_app(
        app, meter_provider=_meter_provider(), excluded_urls=_UNRECORDED_URLS
    )


@contextmanager
def serve_metrics(port: int) -> Iterator[None]:
    server, thread = start_http_server(port)
    try:
        yield
    finally:
        server.shutdown()
        thread.join()
