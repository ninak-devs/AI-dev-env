'''Tests for CR-2: own-grid rendering of sunk ships.'''
import re

from app.static_page import INDEX_HTML


def _extract_function(name):
    match = re.search(r'function %s\(\)\s*\{([\s\S]*?)\n  \}' % name, INDEX_HTML)
    assert match, 'function %s not found in INDEX_HTML' % name
    return match.group(1)


def test_own_grid_marks_all_cells_of_sunk_ships():
    body = _extract_function('renderOwnGrid')

    # The own-grid renderer must check the status of each ship in your_fleet.
    assert re.search(r'\.status\s*===?\s*["\']sunk["\']', body), (
        "renderOwnGrid must check whether a ship's status is 'sunk'"
    )

    # It must iterate over the cells of a ship to mark them.
    cell_loops = re.findall(
        r'for\s*\([^)]*ship\.cells[^)]*\)\s*\{([\s\S]*?)\n\s*\}', body
    )
    assert cell_loops, "renderOwnGrid must iterate over ship.cells"

    # At least one such loop must add the 'sunk' class.
    sunk_in_cell_loop = any(
        'classList.add("sunk")' in loop or "classList.add('sunk')" in loop
        for loop in cell_loops
    )
    assert sunk_in_cell_loop, (
        "renderOwnGrid must add the 'sunk' class to all cells of a sunk ship"
    )


def test_enemy_grid_still_uses_sunk_enemy_cells():
    body = _extract_function('renderEnemyGrid')
    assert 'sunk_enemy_cells' in body, (
        "renderEnemyGrid must still use sunk_enemy_cells to mark sunk enemy ships"
    )
    assert re.search(r'classList\.add\(["\']sunk["\']\)', body), (
        "renderEnemyGrid must still add the 'sunk' class"
    )
