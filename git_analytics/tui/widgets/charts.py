"""Plotext-backed chart widgets."""

from typing import Any, List, cast

from textual_plotext import PlotextPlot

from git_analytics.tui.data import hex_to_rgb


class StackedBarChart(PlotextPlot):
    def render_series(
        self,
        labels: List[str],
        values: List[List[int]],
        colors: List[str],
        ylabel: str = "",
    ) -> None:
        plot = self.plt
        plot.clear_figure()

        if not labels or not values:
            plot.title("no data")
            self.refresh(layout=True)
            return

        # textual-plotext ships stale stubs: the runtime stacked_bar accepts a
        # list of RGB colors, the .pyi only allows one.
        cast(Any, plot).stacked_bar(
            labels,
            values,
            color=[hex_to_rgb(color) for color in colors],
        )
        if ylabel:
            plot.ylabel(ylabel)
        self.refresh(layout=True)
