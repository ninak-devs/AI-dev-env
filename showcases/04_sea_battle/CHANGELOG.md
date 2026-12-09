# Changelog

## [1.1.1] - 2026-12-09

### Corrective (CR-2)
- Updated renderOwnGrid in the static page to iterate each ship's cells and add the 'sunk' class when the ship's status is 'sunk', so all cells of a sunk own ship display as sunk.
- Tests: tests/test_cr2_cr2_own_grid.py


## [1.1.0] - 2026-12-09

### Additive (CR-1)
- Added a backwards-compatible sunk_enemy_cells state field plus ship_length on incoming shots, and updated the HTML client to show player identity, win/loss and textual shot results while hiding the Resign button once the game is finished.
- Tests: tests/test_cr1_cr1_page.py, tests/test_cr1_cr1_state.py

