from git_analytics.tui.widgets.donut import donut_cells


def _chars(rows):
    return {char for row in rows for char, _ in row}


def test_zero_values_render_blank():
    rows = donut_cells([0, 0], width=10, height=5)

    assert len(rows) == 5
    assert all(char == " " for row in rows for char, _ in row)


def test_pie_fills_the_centre_and_leaves_the_corners_blank():
    rows = donut_cells([1], width=10, height=5, inner_ratio=0)

    assert rows[2][5][0] != " "
    assert rows[0][0][0] == " "
    assert rows[4][9][0] == " "


def test_doughnut_leaves_the_centre_blank():
    rows = donut_cells([1], width=10, height=5, inner_ratio=0.55)

    assert rows[2][5] == (" ", -1)
    assert any(char != " " for row in rows for char, _ in row)
    assert _chars(rows) != {" "}


def test_sectors_start_at_twelve_oclock_and_run_clockwise():
    rows = donut_cells([1, 1], width=10, height=5)

    top = rows[0][5]
    bottom = rows[4][5]
    right = rows[2][9]

    assert top[1] == 0
    assert bottom[1] == 1
    assert right[1] == 0


def test_rendered_donut_keeps_top_row_indent():
    from git_analytics.tui.widgets.donut import BrailleDonut

    donut = BrailleDonut()
    donut.render_values([1, 1])

    first_line = str(donut.render()).splitlines()[0]
    # The top arc is horizontally centred; stripping it flush-left
    # detaches it from the body below.
    assert first_line.startswith(" ")
