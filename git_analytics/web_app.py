import os
from datetime import datetime

import falcon  # type: ignore

from git_analytics.interfaces import StatsEngine
from git_analytics.server import AnalysisUnavailable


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
            raise falcon.HTTPBadRequest("Invalid date format", "Use YYYY-MM-DD")

        try:
            data = self._engine.run(start_date=start_date, stop_date=stop_date)
        except AnalysisUnavailable as exc:
            raise falcon.HTTPServiceUnavailable(description=str(exc)) from exc
        result = {key: dict(value) for key, value in data.items()}

        resp.media = result


def create_web_app(engine: StatsEngine) -> falcon.App:
    app = falcon.App()
    analytics_resource = GitAnalyticsResource(engine)

    static_path = os.path.dirname(os.path.abspath(__file__)) + "/static/"
    app.add_static_route("/", static_path)
    app.add_route("/", analytics_resource, suffix="index")
    app.add_route("/api/statistics", analytics_resource, suffix="statistics")

    return app


def create_json_app(engine: StatsEngine) -> falcon.App:
    """JSON-only app for the Unix socket listener.

    The local TUI never needs the static assets, and the daemon's UDS endpoint
    is documented as JSON-only, so unknown paths (including ``/``) are 404s.
    """
    app = falcon.App()
    app.add_route("/api/statistics", GitAnalyticsResource(engine), suffix="statistics")
    return app
