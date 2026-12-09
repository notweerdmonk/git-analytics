"""Plotext-backed chart widgets."""

from typing import Any, List, Literal, Sequence, cast

from textual_plotext import PlotextPlot

from git_analytics.tui.data import hex_to_rgb


class BarChart(PlotextPlot):
    def render_series(
        self,
        labels: List[str],
        values: Sequence[Sequence[int]],
        colors: Sequence[str],
        stacked: bool = True,
        orientation: Literal["vertical", "horizontal"] = "vertical",
        ylabel: str = "",
    ) -> None:
        plot = self.plt
        plot.clear_figure()

        if not labels or not values:
            plot.title("no data")
            self.refresh(layout=True)
            return

        rgb = [hex_to_rgb(color) for color in colors]
        if stacked:
            # textual-plotext ships stale stubs: the runtime stacked_bar accepts
            # a list of RGB colors, the .pyi only allows one.
            cast(Any, plot).stacked_bar(labels, values, color=rgb, orientation=orientation)
        else:
            for series, color in zip(values, rgb):
                plot.bar(labels, list(series), color=color, orientation=orientation)
        if ylabel:
            plot.ylabel(ylabel)
        self.refresh(layout=True)
