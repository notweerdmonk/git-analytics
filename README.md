# Git-Analytics

[![PyPI](https://img.shields.io/pypi/v/git-analytics.svg?color=green)](https://pypi.org/project/git-analytics/)
[![Python Versions](https://img.shields.io/pypi/pyversions/git-analytics.svg)](https://pypi.org/project/git-analytics/)
[![code quality check](https://github.com/n0rfas/git-analytics/actions/workflows/code-check-dev.yml/badge.svg?branch=dev)](https://github.com/n0rfas/git-analytics/tree/dev)
[![python versions check](https://github.com/n0rfas/git-analytics/actions/workflows/python-matrix-main.yml/badge.svg?branch=main)](https://github.com/n0rfas/git-analytics/tree/main)

The detailed analysis tool for git repositories.

## Installation

The latest stable version can be installed directly from PyPI:

```sh
pip install git-analytics
```

## Usage

```sh
git-analytics              # terminal UI (default)
git-analytics --server     # web dashboard at http://127.0.0.1:8000/
git-analytics --connect    # terminal UI attached to a running server
```

With no flags, `git-analytics` analyzes the current repository and opens the
terminal dashboard. `--server` runs only the web dashboard (browser UI plus a
JSON API on a Unix socket). `--connect [endpoint]` opens the terminal UI
against an already running server; the endpoint may be `http://host:port`, a
Unix socket path, or a bare `host:port` (for example `127.0.0.1:8000`).

The default local mode is supported on macOS and Linux, which provide the
Unix-domain socket it uses. On Windows, run `--server` and attach the
terminal UI with `--connect http://127.0.0.1:8000` (TCP works everywhere).

### Terminal UI keys

| Key | Action |
|---|---|
| `1`-`4`, `O` `A` `L` `C` | Overview / Authors / Lines of code / Commits |
| `j` `k`, arrows | move in the sidebar, menus, dropdowns, and tables (like the arrow keys) |
| `Ctrl+D` / `Ctrl+U` | page down / up in the focused widget |
| `Shift+J` / `Shift+K`, `PgDn` / `PgUp` | scroll the current pane |
| `Tab` / `Shift+Tab` | cycle panes (sidebar / content) |
| `Space` / `l`, `Ctrl+Space` / `h` | next / previous item in the current pane |
| `r` | focus the range selector and open its menu |
| `R` | reload statistics |
| `s` | toggle the sidebar |
| `S` | show (if hidden) and focus the sidebar |
| `?` | help |
| `q` / `Ctrl+C` | quit |

The bottom legend mirrors these shortcuts: each view shows its digit
followed by the view name with its mnemonic letter highlighted in bold
(for example `1` **O**verview), plus `r Range`, `R Reload`, `? Help`,
`s Sidebar`, `q Quit`, and `^p Palette` (the command palette). The
connected endpoint (`TCP http://…` or `UDS unix://…`) is shown at the
right of the same row; on narrow terminals it yields first —
ellipsized, and collapsed to a bare `…` at the 120-column minimum
(the full endpoint is also in the `?` help screen).

The terminal UI needs a terminal of at least 120x40; smaller windows show a
notice instead of the dashboard.

## Screenshots

Terminal UI (240x67, "All the time" range), mirroring the web dashboard's
[web UI screenshots](https://git-analytics.com/screenshots):

![TUI overview](docs/tui-overview.svg)

![TUI authors](docs/tui-authors.svg)

![TUI author details](docs/tui-author-details.svg)

![TUI lines of code](docs/tui-loc.svg)

![TUI commits](docs/tui-commits.svg)

## Development

### Installation

```bash
poetry install --with dev
```

### Running

```bash
poetry run git-analytics
```

### Tests

```bash
poetry run pytest
poetry run pytest --cov=git_analytics --cov-report=term-missing --cov-fail-under=45
```

### Type Checking

```bash
poetry run mypy .
```

### Linting

```bash
poetry run ruff check .
poetry run ruff check --select I .
```
