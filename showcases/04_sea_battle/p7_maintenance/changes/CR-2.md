# CR-2: Own-grid rendering marks only the final shot cell of a sunk player ship as sunk instead of all cells of that ship, violating REQ-8.2 and NFR-10.

- Category: **corrective**, SemVer: **patch** (1.1.0 -> 1.1.1)
- Status: closed

## Request

Bug found in browser play-testing of 1.1.0: when a player's ship is sunk, that player's own grid ('Your grid') marks only the cell of the final shot as sunk; the other cells of the same ship stay marked as hit. CR-1 required all cells of a sunk ship to be marked as sunk on both grids. The state response already has the data: every ship in your_fleet carries status 'sunk' and its cells. Expected: on the own grid, every cell of a ship whose status is 'sunk' gets the sunk style. The enemy grid already works and must stay as it is. Please add a test that checks the own-grid rendering logic, not only that a text appears in the page.

## 1. Reproduce

- Affected: REQ-8.2, REQ-7.2, NFR-10, static_page.INDEX_HTML (renderOwnGrid), GameService (state projection already supplies your_fleet status/cells)
- Expected: On the player's own grid, every cell of a ship whose your_fleet status is 'sunk' must receive the sunk style, so cells (0,0), (0,1), and (0,2) all show as sunk, not only the final-hit cell (0,2). The enemy grid's existing sunk_enemy_cells rendering must remain unchanged.
- Actual: renderOwnGrid first marks own ship cells as 'ship', then iterates opponent_shots and applies 'sunk' only to the individual shot whose result is 'sunk'. Thus only the final shot cell (0,2) becomes sunk; the earlier hit cells (0,0) and (0,1) remain marked as hit even though the ship's status in your_fleet is 'sunk'.
1. Start the server with a temporary SQLite database and open GET / in a browser or JS DOM test harness.
2. Create a game with POST /api/games; capture game_id, join_code and player 1 token.
3. Join with POST /api/games/{join_code}/join; capture player 2 token.
4. Place a valid player 1 fleet containing a length-3 horizontal ship at cells (0,0), (0,1), (0,2), plus the other required ships without overlap.
5. Place a valid player 2 fleet.
6. Have player 1 fire a miss, then player 2 fire at (0,0), player 1 fire a miss, player 2 fire at (0,1), player 1 fire a miss, and player 2 fire at (0,2) to sink player 1's length-3 ship.
7. GET /api/games/{game_id}/state with player 1's token and confirm your_fleet contains that ship with status 'sunk' and cells [[0,0],[0,1],[0,2]], while opponent_shots contains hit at (0,0), hit at (0,1), and sunk at (0,2).
8. Render that state through the page's own-grid rendering logic, or call renderOwnGrid with the state fixture, and inspect the CSS classes of ownGrid cells (0,0), (0,1), and (0,2).

## 2. Failing test

- Files: tests/test_cr2_cr2_own_grid.py
- Red confirmed: True
- Run: RED as expected: 1 new test(s) fail.
FAILED tests/test_cr2_cr2_own_grid.py::test_own_grid_marks_all_cells_of_sunk_ships

## 3. Fix

- Updated renderOwnGrid in the static page to iterate each ship's cells and add the 'sunk' class when the ship's status is 'sunk', so all cells of a sunk own ship display as sunk.
- Changed files: app/static_page.py
- Green confirmed: True
- Run: GREEN: all 5 test files pass, coverage 92%, self-healing attempts 0.

## 4. Classify & version

- The change fixes a defect in own-grid rendering so all cells of a sunk ship are marked sunk, restoring REQ-8.2/NFR-10 behavior without altering the public API. Since it is a backwards-compatible bug fix with no new functionality or breaking changes, a patch bump is appropriate.
- Public API changes: none

## 5. Align design

- Aligned: requirements, all seven diagrams (P3 refine), class diagram (aligned to code: RenderOwnGridTest, StateProjection, WebPage), code, tests, CHANGELOG.md

## Commit message

```
fix: updated renderOwnGrid in the static page to iterate each ship's...

Maintenance CR-2 (corrective, patch): 1.1.0 -> 1.1.1

Request: Bug found in browser play-testing of 1.1.0: when a player's ship is sunk, that player's own grid ('Your grid') marks only the cell of the final shot as sunk; the other cells of the same ship stay marked as hit. CR-1 required all cells of a sunk ship to be marked as sunk on both grids. The state response already has the data: every ship in your_fleet carries status 'sunk' and its cells. Expected: on the own grid, every cell of a ship whose status is 'sunk' gets the sunk style. The enemy grid already works and must stay as it is. Please add a test that checks the own-grid rendering logic, not only that a text appears in the page.
Fix: Updated renderOwnGrid in the static page to iterate each ship's cells and add the 'sunk' class when the ship's status is 'sunk', so all cells of a sunk own ship display as sunk.
Aligned in this commit: requirements, all seven diagrams (P3 refine), class diagram (aligned to code: RenderOwnGridTest, StateProjection, WebPage), code, tests, CHANGELOG.md
New tests: tests/test_cr2_cr2_own_grid.py
```
