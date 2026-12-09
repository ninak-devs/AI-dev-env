# CR-1: CR-1 asks the HTML client and state API to show textual shot results to both players, mark all cells of sunk ships on both grids, display player identity and win/loss text, and hide the Resign button after game end, while keeping the API backwards compatible by adding only new fields.

- Category: **additive**, SemVer: **minor** (1.0.0 -> 1.1.0)
- Status: closed

## Request

Change request from play-testing the deployed game in two browsers: (1) After every shot the page shows the result as text for the shooter, e.g. 'Hit!', 'Miss.' or 'You sank a ship of length 3!', and the opponent sees the incoming result, e.g. 'Your ship of length 3 was sunk.'. (2) All cells of a sunk ship are marked as sunk on both grids, not only the last cell. For this, the state response lists the cells of the player's sunk enemy ships (never ships that are still afloat). (3) The page says 'You are player 1' or 'You are player 2', and at the end 'You won!' or 'You lost.' instead of only the winner's number. (4) The Resign button is hidden once the game is finished. The API stays backwards compatible: only new fields are added.

## 1. Reproduce

- Affected: UR-3, UR-4, REQ-3.2, REQ-4.1, REQ-5.1, REQ-7.2, REQ-7.4, NFR-6, GameService, Game, Player, Ship, Shot, static_page.INDEX_HTML
- Expected: After every accepted shot, the shooter's page displays a textual result ('Hit!', 'Miss.', or 'You sank a ship of length N!'), and the opponent's page displays the corresponding incoming result (for example 'Your ship of length N was sunk.') within the 2-second polling interval. The state response adds a backwards-compatible field listing the cells of the player's fully sunk enemy ships, never afloat ships. Both the player's own grid and enemy grid mark all cells of a sunk ship as sunk. The page displays 'You are player 1' or 'You are player 2', and when finished displays 'You won!' or 'You lost.' instead of only the winner's number. The Resign button is hidden once the game is finished.
- Actual: The fire response contains result and ship_length, but the HTML JavaScript discards the response body and only calls refresh(), so no textual shot result is shown to the shooter. The opponent page uses opponent_shots but renders only hit/miss cell coloring, with no textual incoming result. The state response contains your_shots with result and ship_length and opponent_shots without ship_length, but no field listing the cells of sunk enemy ships. On the enemy grid only the final shot cell of a sunk ship receives the sunk style; earlier hit cells remain hit-styled. On the player's own grid incoming sunk shots are rendered as hit, not sunk. The page does not show 'You are player N'; it shows a status line with the winner as 'winner: player N'. The Resign button remains visible when the game is finished.
1. Start the server with a fresh SQLite database and open the game page in two separate browsers, A and B.
2. In browser A, click 'Create game' and note the join code; in browser B, enter that code and click 'Join game'.
3. In both browsers, generate or enter a valid fleet and click 'Submit fleet' until the game status becomes active.
4. In browser A, fire at a known empty cell in B's fleet; after at most 3 seconds, inspect browser A for a textual shot result such as 'Miss.' and browser B for an incoming-result text.
5. In browser A, fire at one cell of a length-3 ship in B's fleet, then fire at its two remaining cells to sink it; inspect browser A for text such as 'You sank a ship of length 3!' and browser B for text such as 'Your ship of length 3 was sunk.'.
6. Inspect both grids in both browsers and verify that all three cells of the sunk length-3 ship are marked as sunk, not just the final cell.
7. Inspect the page in each browser for 'You are player 1' or 'You are player 2'.
8. Finish the game by sinking the entire enemy fleet or by resigning; verify the page shows 'You won!' for the winner and 'You lost.' for the loser, and that the Resign button is no longer visible or clickable.

## 2. Failing test

- Files: tests/test_cr1_cr1_page.py, tests/test_cr1_cr1_state.py
- Red confirmed: True
- Run: RED as expected: 5 new test(s) fail.
FAILED tests/test_cr1_cr1_state.py::test_state_exposes_all_cells_of_a_sunk_enemy_ship_and_never_afloat_ones
FAILED tests/test_cr1_cr1_state.py::test_incoming_shots_include_ship_length_of_sunk_ship
FAILED tests/test_cr1_cr1_page.py::test_page_shows_player_number_and_outcome_text
FAILED tests/test_cr1_cr1_page.py::test_page_contains_textual_shot_result_messages
FAILED tests/test_cr1_cr1_page.py::test_page_hides_resign_button_once_game_is_finished

## 3. Fix

- Added a backwards-compatible sunk_enemy_cells state field plus ship_length on incoming shots, and updated the HTML client to show player identity, win/loss and textual shot results while hiding the Resign button once the game is finished.
- Changed files: app/service.py, app/static_page.py
- Green confirmed: True
- Run: GREEN: all 4 test files pass, coverage 92%, self-healing attempts 0.

## 4. Classify & version

- The change adds new user-visible feedback, identity/win-loss messages, sunk-cell display, and a new backwards-compatible state field without altering existing API behavior. Since it introduces backwards-compatible new functionality rather than fixing a defect or breaking the public API, a minor version bump is appropriate.
- Public API changes: none

## 5. Align design

- Aligned: requirements, all seven diagrams (P3 refine), class diagram (aligned to code: Game.incomingShots, Game.playerNumber, Game.sunkEnemyCells, StateProjection), code, tests, CHANGELOG.md

## Commit message

```
feat: added a backwards-compatible sunk_enemy_cells state field plus...

Maintenance CR-1 (additive, minor): 1.0.0 -> 1.1.0

Request: Change request from play-testing the deployed game in two browsers: (1) After every shot the page shows the result as text for the shooter, e.g. 'Hit!', 'Miss.' or 'You sank a ship of length 3!', and the opponent sees the incoming result, e.g. 'Your ship of length 3 was sunk.'. (2) All cells of a sunk ship are marked as sunk on both grids, not only the last cell. For this, the state response lists the cells of the player's sunk enemy ships (never ships that are still afloat). (3) The page says 'You are player 1' or 'You are player 2', and at the end 'You won!' or 'You lost.' instead of only the winner's number. (4) The Resign button is hidden once the game is finished. The API stays backwards compatible: only new fields are added.
Fix: Added a backwards-compatible sunk_enemy_cells state field plus ship_length on incoming shots, and updated the HTML client to show player identity, win/loss and textual shot results while hiding the Resign button once the game is finished.
Aligned in this commit: requirements, all seven diagrams (P3 refine), class diagram (aligned to code: Game.incomingShots, Game.playerNumber, Game.sunkEnemyCells, StateProjection), code, tests, CHANGELOG.md
New tests: tests/test_cr1_cr1_page.py, tests/test_cr1_cr1_state.py
```
