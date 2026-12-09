"""Dashboard views."""

from git_analytics.tui.views.authors import AuthorsView
from git_analytics.tui.views.base import BaseView
from git_analytics.tui.views.commits import CommitsView
from git_analytics.tui.views.loc import LocView
from git_analytics.tui.views.overview import OverviewView

__all__ = ["AuthorsView", "BaseView", "CommitsView", "LocView", "OverviewView"]
