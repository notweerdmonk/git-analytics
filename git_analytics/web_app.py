"""Falcon applications: browser web app and JSON-only UDS app."""

import os
from datetime import datetime
from typing import Iterable, Optional

import falcon  # type: ignore

from git_analytics.factory import make_json_payload
from git_analytics.interfaces import StatsEngine
from git_analytics.server import AnalysisUnavailable


def _hostname(host_header: str) -> str:
    host = host_header.strip().lower()
    if host.startswith("["):
        end = host.find("]")
        return host[1:end] if end > 0 else host
    return host.split(":", 1)[0]


class _SecurityMiddleware:
    """Host allowlist (when configured) + nosniff on every response.

    The API is unauthenticated by design (loopback-first deployment);
    the allowlist stops DNS-rebinding reads from arbitrary websites
    while still permitting the configured bind host and loopback names.
    """

    def __init__(self, allowed_hosts: Optional[Iterable[str]] = None) -> None:
        self._allowed = (
            None if allowed_hosts is None else {h.lower().strip("[]") for h in allowed_hosts}
        )

    def process_request(self, req, resp, resource=None, params=None) -> None:
        if self._allowed is None:
            return
        if _hostname(req.host or "") not in self._allowed:
            raise falcon.HTTPForbidden(description="host is not allowed for this server")

    def process_response(self, req, resp, resource=None, params=None) -> None:
        resp.set_header("X-Content-Type-Options", "nosniff")


class GitAnalyticsResource:
    def __init__(self, engine: StatsEngine) -> None:
        self._engine = engine

    def on_get_index(self, req, resp):
        raise falcon.HTTPMovedPermanently("index.html")

    def on_get_statistics(self, req, resp):
        start_str = req.get_param("start_date")
        stop_str = req.get_param("stop_date")

        try:
            start_date = datetime.strptime(start_str, "%Y-%m-%d").date() if start_str else None
            stop_date = datetime.strptime(stop_str, "%Y-%m-%d").date() if stop_str else None
        except ValueError:
            raise falcon.HTTPBadRequest(title="Invalid date format", description="Use YYYY-MM-DD")

        if start_date is not None and stop_date is not None and start_date > stop_date:
            raise falcon.HTTPBadRequest(
                title="Invalid date range", description="start_date must be on or before stop_date"
            )

        try:
            data = self._engine.run(start_date=start_date, stop_date=stop_date)
        except AnalysisUnavailable as exc:
            raise falcon.HTTPServiceUnavailable(description=str(exc)) from exc
        resp.media = make_json_payload(data)


def create_web_app(
    engine: StatsEngine, allowed_hosts: Optional[Iterable[str]] = None
) -> falcon.App:
    app = falcon.App(middleware=[_SecurityMiddleware(allowed_hosts)])
    analytics_resource = GitAnalyticsResource(engine)

    static_path = os.path.dirname(os.path.abspath(__file__)) + "/static/"
    app.add_static_route("/", static_path)
    app.add_route("/", analytics_resource, suffix="index")
    app.add_route("/api/statistics", analytics_resource, suffix="statistics")

    return app


def create_json_app(
    engine: StatsEngine, allowed_hosts: Optional[Iterable[str]] = None
) -> falcon.App:
    """JSON-only app for the Unix socket listener.

    The local TUI never needs the static assets, and the daemon's UDS endpoint
    is documented as JSON-only, so unknown paths (including ``/``) are 404s.
    """
    app = falcon.App(middleware=[_SecurityMiddleware(allowed_hosts)])
    app.add_route("/api/statistics", GitAnalyticsResource(engine), suffix="statistics")
    return app
