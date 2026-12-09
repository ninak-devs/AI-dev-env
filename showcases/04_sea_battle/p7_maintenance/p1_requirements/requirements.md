# Requirements

## Raw description

Sea Battle: a two-player naval guessing game played in the browser. One player creates a game and gets a short join code; the second player joins with that code from another browser. Each player places a fleet on their own 10x10 grid (one ship of length 5, one of 4, two of 3, one of 2; horizontal or vertical, inside the grid, not overlapping, not touching is not required). When both fleets are placed, players take turns firing at a cell of the opponent's grid; the game answers hit, miss, or "sunk" with the ship's length, and the turn passes to the other player after every shot. Firing at the same cell twice is rejected. The first player to sink the whole enemy fleet wins and the game ends. Each player only ever sees their own ships plus the results of their own shots, never the opponent's ship positions; every player gets a secret token when creating or joining, and every action needs it, so nobody can peek or shoot out of turn. Games are kept in a local SQLite file so a server restart does not lose a game in progress. Python standard library only (no third-party packages), a JSON HTTP API plus one simple HTML page that polls for the opponent's moves.

## User requirements

- UR-1: A player must be able to create a two-player Sea Battle game and receive a short join code, and a second player must be able to join that same game from another browser using the code.
- UR-2: Each player must be able to place a fleet of one length-5, one length-4, two length-3 and one length-2 ship on their own 10x10 grid, with horizontal or vertical orientation, inside the grid, and without overlap; ships may touch.
- UR-3: Once both fleets are placed, players must take turns firing at opponent cells and receive hit, miss, or sunk-with-length results, with duplicate shots at the same cell rejected and the turn passing after every accepted shot.
- UR-4: The first player to sink the entire enemy fleet must win and the game must end; a resign action must end the game and make the other player the winner; no timeout may end a game.
- UR-5: A player must only see their own ships and the results of their own shots, never the opponent's ship positions, and every game action must require the player's secret token so nobody can peek or shoot out of turn.
- UR-6: All games must be stored in a local SQLite file so in-progress games survive a server restart, and all games must be retained without automatic deletion.
- UR-7: Every mutating game action must be executed in a single SQLite transaction so concurrent actions are serialized, exactly one conflicting action is accepted, and the other is rejected with 409 and no state change.
- UR-8: The system must provide a JSON HTTP API and one simple HTML page that polls for opponent moves every 2 seconds, using only the Python standard library and plain HTTP on localhost or a trusted local network.
- UR-9: The HTML page must let each player build their fleet either with a 'Random fleet' button that generates a valid random placement in the browser and shows it on the player's own grid before submission, or by entering each ship manually with a start cell and orientation; the server must still validate every submitted fleet as specified.
- UR-10: The HTML page must give clear textual feedback: after every shot the shooter sees a result message such as 'Hit!', 'Miss.' or 'You sank a ship of length 3!', and the opponent sees the incoming result such as 'Your ship of length 3 was sunk.'; all cells of a sunk ship must be marked as sunk on both grids; the page must state whether the player is player 1 or player 2 and, when the game is finished, show 'You won!' or 'You lost.'; the Resign button must be hidden once the game is finished.

## System requirements

### REQ-1.1 - Create game and issue join code

Refines: UR-1

POST /api/games creates a new game. The response is JSON containing a unique game_id, a short join_code of exactly 6 uppercase alphanumeric characters [A-Z0-9], and a player_token for the creator. The creator is stored as player 1. The initial game status is waiting_for_opponent. The join_code must not equal the player_token.

Acceptance criteria:
- A POST /api/games request returns HTTP 200 and a JSON body with non-empty game_id, join_code matching ^[A-Z0-9]{6}$, and player_token of at least 32 characters.
- Two consecutive create requests produce different join_codes and different player_tokens with probability 1 for the tested cases.
- The created game is persisted in SQLite with status waiting_for_opponent and one associated player.
- The player_token is not the same string as the join_code.

### REQ-1.2 - Join game by code

Refines: UR-1

POST /api/games/{join_code}/join joins the second player to the game identified by join_code. On success it returns HTTP 200 with game_id and a new player_token for player 2, and changes game status to waiting_for_fleets. Unknown join_code returns HTTP 404. A game that already has two players returns HTTP 409. A request cannot create a third player.

Acceptance criteria:
- Joining with a valid unused code returns HTTP 200, a distinct player_token from the creator's token, and changes the stored game status to waiting_for_fleets.
- Joining with an unknown code returns HTTP 404 and does not create a game or player.
- Joining an already-full game returns HTTP 409 and leaves the existing two players and game state unchanged.
- After a successful join, the game record contains exactly two players: the creator and the joiner.

### REQ-1.3 - Token authentication for every game action

Refines: UR-5

After creation or joining, every game-specific API request must include the requesting player's player_token. Missing or invalid tokens return HTTP 401 and do not modify state. A token is valid for exactly one player in exactly one game. The server must not return another player's token in any response and must not write player tokens to logs or the HTML page.

Acceptance criteria:
- A game-specific request without a token returns HTTP 401 and leaves the database unchanged.
- A game-specific request with another player's token is rejected with HTTP 401 or HTTP 403 and leaves state unchanged.
- A state response for player A does not contain player B's token in any field or header visible to player A.
- Log output from create, join, placement, fire, state and resign actions contains no player_token values.

### REQ-2.1 - Fleet composition and placement validity

Refines: UR-2

Each player's fleet consists of exactly five ships with lengths 5, 4, 3, 3 and 2 on a 10x10 grid with rows and columns numbered 0 through 9. Each ship occupies contiguous cells in one row or one column. Every ship cell must be inside the grid. No two ships may occupy the same cell. Ships are allowed to touch. The fleet must contain exactly the specified multiset of lengths.

Acceptance criteria:
- A fleet with ship lengths [5,4,3,3,2] placed legally is accepted.
- A fleet with any missing, extra, or wrong-length ship is rejected with HTTP 400.
- A ship extending outside row or column 0..9 is rejected with HTTP 400.
- Two ships overlapping on at least one cell are rejected with HTTP 400.
- Ships that touch but do not overlap are accepted.

### REQ-2.2 - Atomic fleet placement

Refines: UR-2

POST /api/games/{game_id}/fleet with a valid player_token submits the complete fleet for that player as a list of five ships. Validation is all-or-nothing: if any ship is invalid, HTTP 400 is returned and the player's stored fleet is unchanged. Submitting a fleet twice for the same player returns HTTP 409. A player may place only their own fleet.

Acceptance criteria:
- A valid complete fleet request returns HTTP 200 and stores exactly five ships for that player.
- An invalid fleet request returns HTTP 400 and the database contains no partial fleet for that player.
- A second fleet submission by the same player returns HTTP 409 and the stored fleet is unchanged.
- A request using player A's token cannot place player B's fleet.

### REQ-2.3 - Game activation when both fleets are placed

Refines: UR-3

When both players have submitted valid fleets, the game status changes to active and the creator (player 1) has the first turn. No shot is accepted before both fleets are placed.

Acceptance criteria:
- After only player 1 places a fleet, the game status remains waiting_for_fleets and firing returns HTTP 409.
- After both players place fleets, the game status becomes active and the creator is recorded as the current player.
- A fire request by the non-current player immediately after activation returns HTTP 409 with no state change.

### REQ-2.4 - Random fleet generation in the browser

Refines: UR-9

The HTML page provides a control labelled 'Random fleet' that generates a complete fleet of lengths 5, 4, 3, 3 and 2 entirely in browser JavaScript. Each generated ship is contiguous, horizontal or vertical, inside the 10x10 grid, and no two ships overlap; ships may touch. The generated placement is displayed on the player's own grid before submission and is not sent to the server until the player explicitly submits the fleet. The server continues to validate every submitted fleet as specified in REQ-2.1 and REQ-2.2.

Acceptance criteria:
- The HTML page contains a control labelled 'Random fleet'.
- Clicking 'Random fleet' produces a fleet with exactly the lengths 5, 4, 3, 3 and 2 that satisfies all placement rules of REQ-2.1.
- The generated fleet is rendered on the player's own grid before any fleet submission request is sent.
- No fleet submission request is sent to the server until the player explicitly submits the generated fleet.
- Repeated clicks on 'Random fleet' produce valid fleets and do not always produce the identical placement.
- A fleet generated by the button is accepted by POST /api/games/{game_id}/fleet when submitted by the owning player.

### REQ-2.5 - Manual ship entry for fleet placement

Refines: UR-9

The HTML page allows the player to enter each of the five ships manually by specifying a start cell (row and column in 0..9) and an orientation (horizontal or vertical). Each entered ship is displayed on the player's own grid. The page prevents submission until all five ships of the required lengths have been entered and pass the same placement rules as REQ-2.1. Client-side validation is advisory only; the server remains authoritative and still validates every submitted fleet.

Acceptance criteria:
- The HTML page provides inputs for a start row, start column and orientation for each of the five ships.
- Each manually entered ship is rendered on the player's own grid before submission.
- The page does not allow submission while any of the five ships is missing or while the entered placement violates the rules of REQ-2.1.
- A manually entered valid fleet is accepted by POST /api/games/{game_id}/fleet when submitted by the owning player.
- A manually entered invalid fleet that bypasses client-side checks is still rejected by the server with HTTP 400 and no partial fleet is stored.

### REQ-3.1 - Fire validation

Refines: UR-3

POST /api/games/{game_id}/fire with a valid player_token and target row and column fires at the opponent grid. The game must be active, the requester must be the current player, the cell must be within row 0..9 and column 0..9, and the player must not have fired at that same target cell before. Missing or invalid token returns HTTP 401. Out-of-turn, inactive-game, out-of-bounds or duplicate-cell requests return HTTP 409 or HTTP 400 respectively and leave state unchanged.

Acceptance criteria:
- A valid shot by the current player returns HTTP 200 and records exactly one new shot.
- A shot by the non-current player returns HTTP 409 and records no shot.
- A shot outside row/column 0..9 returns HTTP 400 and records no shot.
- A shot at a cell the same player already targeted returns HTTP 409 and records no shot.

### REQ-3.2 - Hit, miss, and sunk-with-length results

Refines: UR-3

When an accepted shot targets a cell with no enemy ship, the result is miss. When it targets an enemy ship cell and at least one other cell of that ship remains unhit, the result is hit. When it targets the last unhit cell of an enemy ship, the result is sunk and the response includes the sunk ship's length. The response includes the target row, column, result, and for sunk also ship_length. The sunk ship's length is also stored with the shot record so that it can be reported to the defending player in their state response (see REQ-4.1).

Acceptance criteria:
- Firing at an empty cell returns result 'miss'.
- Firing at a ship cell that does not complete the ship returns result 'hit' with no ship_length.
- Firing at the final unhit cell of a length-5 ship returns result 'sunk' and ship_length 5.
- Firing at the final unhit cell of a length-2 ship returns result 'sunk' and ship_length 2.
- The stored shot record for a sunk result retains the sunk ship's length and makes it available to the defending player's state response.

### REQ-3.3 - Duplicate shots are rejected

Refines: UR-3

For each player and game, a target cell may be fired at successfully at most once. Any later shot by the same player at an already-targeted cell is rejected and does not change the turn, shot history, or game status.

Acceptance criteria:
- After player 1 fires at cell (3,4), a second player-1 shot at (3,4) returns HTTP 409.
- The rejected duplicate shot does not add an additional shot record.
- The rejected duplicate shot does not change whose turn it is.
- Firing at a different untargeted cell is still accepted.

### REQ-3.4 - Turn passes after every accepted shot

Refines: UR-3

After every accepted shot, including miss, hit, and sunk, the current turn switches to the other player unless that shot has just won the game.

Acceptance criteria:
- After a miss, the stored current player changes from player 1 to player 2.
- After a hit, the stored current player changes from player 1 to player 2.
- After a sunk result that does not end the game, the stored current player changes from player 1 to player 2.
- The other player can immediately fire on their next request.

### REQ-3.5 - Win when entire enemy fleet is sunk

Refines: UR-4

After an accepted shot, if all cells of all five opponent ships have been hit, the game status becomes finished, the shooter is recorded as winner, and the response indicates game over. After finishing, no further fire or resign actions are accepted.

Acceptance criteria:
- A game in which all 17 enemy ship cells have been hit transitions to status finished immediately after the final hit.
- The winner field equals the player who fired the final shot.
- A subsequent fire request returns HTTP 409 and records no shot.
- A subsequent resign request after a win returns HTTP 409 and does not change the winner.

### REQ-4.1 - Private view of each player's state

Refines: UR-5

GET /api/games/{game_id}/state with a valid player_token returns that player's own fleet coordinates, the player's own shot results including row, column, result and sunk ship lengths, the current turn, and game status. It also returns the player's player_number (1 or 2), the winner when the game is finished, the list of incoming shots fired at the player by the opponent with their result and, for sunk results, the sunk ship's length, and a sunk_enemy_cells list containing every cell of each enemy ship the requesting player has fully sunk. Each ship in the your_fleet list carries a status field ('afloat' or 'sunk') together with its cells. It must not include the opponent's ship coordinates, any cell of an enemy ship that is still afloat, or any representation that directly reveals unhit opponent ship positions.

Acceptance criteria:
- Player A's state response includes all coordinates of player A's own five ships.
- Player A's state response includes every shot player A has fired with its result.
- Player A's state response does not contain any coordinate of a player B ship that player A has not already hit.
- Player B's token does not appear in player A's response.
- Player A's state response includes a sunk_enemy_cells list containing every cell of each player B ship that player A has fully sunk.
- sunk_enemy_cells never contains a cell of an enemy ship that is not yet fully sunk, and never contains a cell of player A's own ships.
- Player A's state response includes each incoming shot fired by player B at player A, with its row, column and result, and with ship_length when the result is sunk.
- Player A's state response includes player_number 1 for the creator and 2 for the joiner, and includes the winner once the game is finished.
- Every ship in your_fleet carries a status of 'afloat' or 'sunk', and a ship's status is 'sunk' exactly when all of its cells have been hit by the opponent.

### REQ-4.2 - No peeking or shooting out of turn

Refines: UR-5

A player token authorizes only that player's own actions. A player cannot read the opponent's private fleet, place the opponent's fleet, fire on the opponent's behalf, or fire when it is not their turn. Such requests are rejected with HTTP 401, HTTP 403, or HTTP 409 as appropriate and leave state unchanged.

Acceptance criteria:
- Using player A's token to fire when it is player B's turn returns HTTP 409 and records no shot.
- Using player A's token to submit player B's fleet returns HTTP 401 or HTTP 403 and leaves player B's fleet unchanged.
- A state request with player A's token never exposes player B's un-hit ship coordinates.
- There is no API endpoint that returns a player's token or the opponent's full fleet to the other player.
- sunk_enemy_cells in player A's state response never reveals any cell of a player B ship that is still afloat.

### REQ-5.1 - Resign action

Refines: UR-4

POST /api/games/{game_id}/resign with a valid player_token is allowed when the game has two players and status is waiting_for_fleets or active. It immediately changes status to finished and records the other player as winner. Resigning a game with fewer than two players or an already finished game returns HTTP 409 and leaves state unchanged.

Acceptance criteria:
- When player 1 resigns an active game, the game status becomes finished and the winner is player 2.
- When player 2 resigns a waiting_for_fleets game, the game status becomes finished and the winner is player 1.
- A resign request after the game is already finished returns HTTP 409 and does not change the recorded winner.
- A resign request on a game with only the creator returns HTTP 409 and leaves the game status unchanged.

### REQ-5.2 - No timeout or automatic forfeit

Refines: UR-4

The server must not contain any timeout, inactivity timer, scheduled task, or request-based rule that ends, forfeits, or otherwise changes a game because of elapsed time. A game remains in waiting_for_opponent, waiting_for_fleets, or active indefinitely until it is won or a player resigns.

Acceptance criteria:
- A game with no activity remains in its current status after repeated state checks over an extended test interval.
- There is no server configuration value that automatically ends a game after a time limit.
- Stopping and restarting the server does not change an unfinished game's status or turn because of elapsed time.
- Only a win or a valid resign request changes an unfinished game to finished.

### REQ-6.1 - SQLite persistence of all game state

Refines: UR-6

The server stores games, players, join codes, player tokens, fleet ship coordinates, shot history, current turn, status, and winner in a local SQLite database file. On startup the server opens the existing database file and reconstructs game state from it. A server restart must not lose an in-progress game.

Acceptance criteria:
- Create a game, place both fleets, fire at least two shots, stop the server, restart it, and GET state returns the same fleets, shots, current turn and status.
- The SQLite file contains records for game, players, ships and shots after the actions above.
- Deleting no database file and restarting does not reset any game to waiting_for_opponent or lose a player token.
- A finished game's winner remains the same after a server restart.
- After a restart, sunk_enemy_cells and the incoming shot records with ship_length are reconstructed identically from the SQLite file.

### REQ-6.2 - Retain all games without automatic deletion

Refines: UR-6

The server must not automatically delete finished, abandoned, waiting, or active games. No cleanup job, TTL, or retention limit may remove game records in this version.

Acceptance criteria:
- A finished game remains queryable in SQLite after the server is restarted.
- An unfinished waiting game remains queryable after the server is restarted.
- No code path deletes rows from the games, players, ships, or shots tables during normal operation.
- Creating and finishing multiple games leaves all prior game records present.

### REQ-6.3 - Transactional concurrency for game actions

Refines: UR-7

Every mutating game action is executed inside one SQLite transaction that reads the current game state, validates the action, writes the result, and commits. If two requests for the same game conflict, exactly one transaction succeeds and the other observes the updated state and is rejected with HTTP 409 'not your turn' or the appropriate conflict response, with no partial or double state change.

Acceptance criteria:
- Two simultaneous fire requests for the same active game result in exactly one HTTP 200 and one HTTP 409.
- The SQLite shot table contains exactly one new shot after the two simultaneous requests.
- The turn has advanced exactly once after the two simultaneous requests.
- The rejected request does not change ships, shots, turn, status, or winner.

### REQ-7.1 - JSON HTTP API

Refines: UR-8

The server exposes HTTP endpoints for creating a game, joining a game, placing a fleet, firing, reading state and resigning. All API responses use Content-Type application/json and error responses are JSON objects containing at least an error code and message. The API is implemented with the Python standard library.

Acceptance criteria:
- Every API success response has Content-Type application/json and a parseable JSON body.
- Every API error response has Content-Type application/json and contains an error code and message.
- The server starts using only Python standard library modules and no third-party packages.
- All required actions are reachable through documented HTTP methods and paths.

### REQ-7.2 - Single HTML page with 2-second polling

Refines: UR-8

GET / serves one HTML page. The page uses browser JavaScript to poll the player's game state endpoint every 2000 milliseconds and updates the display of the player's own fleet, own shot results, current turn, game status and winner when finished. The page must not expose either player's token in shared or opponent-visible content.

Acceptance criteria:
- The HTML page contains a polling interval of 2000 ms for game state.
- The page displays the player's own ships, own shot results, current turn and game status.
- After the opponent fires, the firing result is visible in the player's browser within 3 seconds under normal local network conditions.
- The page does not render the opponent's token or the opponent's un-hit ship coordinates.
- The page updates the textual shot result, the sunk-cell markings, the player identity and the win/loss message from the polled state without a manual page reload.

### REQ-7.3 - Python standard library only

Refines: UR-8

The implementation must run with the Python standard library only. No third-party packages, frameworks, database drivers, or frontend build tools may be required. SQLite access uses the standard library sqlite3 module and the HTTP server uses the standard library.

Acceptance criteria:
- Starting the server in a clean Python environment with no pip-installed packages succeeds.
- The repository contains no import of a non-standard-library module required to run the game.
- The game can be started with a single standard Python command.
- No package installation step is required to run the application.

### REQ-7.4 - Fleet placement controls on the single HTML page

Refines: UR-9

The single HTML page served at GET / includes the fleet placement controls required by REQ-2.4 and REQ-2.5: a 'Random fleet' button and manual start-cell/orientation inputs for each of the five ships. The page renders the player's own 10x10 grid and shows the current candidate fleet on it before submission. Submitting the fleet sends the five ships to POST /api/games/{game_id}/fleet with the player's token. The page must not display the opponent's ships or token.

Acceptance criteria:
- The HTML page contains both a 'Random fleet' control and manual start-cell/orientation inputs for five ships.
- The page renders the player's own 10x10 grid and displays the candidate fleet on it before submission.
- Submitting the fleet sends exactly five ships to POST /api/games/{game_id}/fleet with the player's token.
- The page does not display the opponent's ship coordinates or the opponent's token.
- The page remains usable without any third-party JavaScript library or build step.

### REQ-8.1 - Textual shot result messages for shooter and opponent

Refines: UR-10

After every accepted shot the HTML page shows a textual result message to the shooter: 'Hit!' for a hit, 'Miss.' for a miss, and 'You sank a ship of length N!' for a sunk result, where N is the sunk ship's length. The page also shows the opponent the incoming result of each shot fired at them: 'Your ship of length N was sunk.' for a sunk result, and a corresponding textual indication for a hit on one of their ships and for a miss. The messages are derived from the fire response and from the incoming shot records in the state response.

Acceptance criteria:
- After the player fires a miss, the page displays the text 'Miss.'.
- After the player fires a hit, the page displays the text 'Hit!'.
- After the player fires a shot that sinks a length-3 ship, the page displays the text 'You sank a ship of length 3!'.
- The defending player's page displays 'Your ship of length 3 was sunk.' after that ship is sunk.
- The defending player's page displays a textual indication for each incoming hit and miss.
- The messages are shown without a manual page reload and within the 3000 ms polling bound.

### REQ-8.2 - All cells of sunk ships marked on both grids

Refines: UR-10

The state response exposes a sunk_enemy_cells list containing every cell of each enemy ship the requesting player has fully sunk, and never a cell of an enemy ship that is still afloat. Each ship in the state response's your_fleet list carries a status field ('afloat' or 'sunk') and its list of cells. The HTML page marks all cells in sunk_enemy_cells as sunk on the player's view of the opponent grid, not only the cell of the final hit. On the player's own grid the page marks every cell of each own ship whose status is 'sunk' as sunk, not only the cell of the final shot; cells of own ships that have been hit but are still afloat remain marked as hit. The enemy-grid rendering is unchanged by this fix.

Acceptance criteria:
- When a ship is sunk, all of its cells appear in sunk_enemy_cells in the shooter's state response.
- sunk_enemy_cells contains no cell of an enemy ship that is still afloat.
- The opponent grid in the page shows every cell of a sunk ship as sunk, not only the last hit cell.
- The player's own grid shows every cell of each of the player's own ships that has been sunk as sunk, not only the cell of the final shot.
- Cells of an own ship that has been hit but is still afloat are rendered as hit, not as sunk.
- The sunk markings persist across a page reload and a server restart because they are derived from persisted shot and ship data.

### REQ-8.3 - Player identity and win/loss messages

Refines: UR-10

The HTML page displays the player's identity as 'You are player 1' for the creator and 'You are player 2' for the joiner, derived from the player_number field of the state response. When the game is finished, the page displays 'You won!' if the requesting player is the recorded winner and 'You lost.' otherwise, instead of only showing the winner's number.

Acceptance criteria:
- The creator's page displays 'You are player 1'.
- The joiner's page displays 'You are player 2'.
- When the requesting player has won, the page displays 'You won!'.
- When the requesting player has lost, the page displays 'You lost.'.
- The identity and win/loss messages are shown without a manual page reload.

### REQ-8.4 - Resign button hidden once the game is finished

Refines: UR-10

The HTML page shows the Resign button only while the game status is waiting_for_fleets or active. Once the game status is finished, the Resign button is hidden and cannot be triggered from the page. The server-side resign endpoint keeps its existing behaviour and still rejects resigning a finished game with HTTP 409.

Acceptance criteria:
- The Resign button is visible while the game status is waiting_for_fleets or active.
- After the game becomes finished, the Resign button is no longer visible on the page.
- The Resign button disappears without a manual page reload, within the 3000 ms polling bound.
- A resign request sent directly to the API for a finished game still returns HTTP 409 and changes no state.

### REQ-8.5 - Backwards-compatible additive API change

Refines: UR-10

The changes for textual results, sunk-cell marking, player identity and win/loss messages are implemented only by adding new response fields (player_number, winner, sunk_enemy_cells, and ship_length on incoming shot records) and new client-side rendering. No existing endpoint, request shape, response field, status code or error format is removed, renamed or changed in meaning, so existing clients continue to work. The 1.1.1 own-grid sunk-rendering fix is client-side only and changes no API.

Acceptance criteria:
- All endpoints, request bodies and previously documented response fields remain present and unchanged in meaning.
- The new fields player_number, winner, sunk_enemy_cells and incoming-shot ship_length are additive and optional for existing clients.
- A client that ignores the new fields still functions for create, join, fleet placement, fire, state and resign.
- No existing HTTP status code or error response format is changed by this version.
- The 1.1.1 own-grid sunk-rendering fix introduces no new endpoint, request field, response field, status code or error format.

### REQ-8.6 - Own-grid sunk rendering driven by ship status, with a rendering-logic test

Refines: UR-10

The own-grid rendering function of the HTML page (renderOwnGrid) derives the style of each own-grid cell from the status of the own ship occupying it: for every ship in your_fleet whose status is 'sunk', all of that ship's cells receive the sunk style; cells of ships whose status is 'afloat' never receive the sunk style, even when some of their cells have been hit. The rendering logic must be covered by an automated test that invokes the own-grid rendering function directly with a state payload containing at least one sunk own ship and one afloat own ship and asserts the resulting per-cell styles, rather than only asserting that some text appears in the page. The enemy-grid rendering logic is not changed by this fix and keeps its existing behaviour.

Acceptance criteria:
- An automated test invokes the own-grid rendering logic with a state payload in which one own ship has status 'sunk' and asserts that every cell of that ship is rendered with the sunk style.
- The same test asserts that cells of an own ship with status 'afloat' are not rendered with the sunk style, even when some of its cells have been hit.
- The test asserts per-cell styles of the rendered own grid, not merely the presence of a text string in the page.
- The test fails against the 1.1.0 behaviour in which only the final-shot cell of a sunk own ship was marked sunk.
- The test is part of the project's test suite and runs without third-party packages, consistent with REQ-7.3.
- The enemy-grid rendering logic is unchanged and its existing sunk-cell behaviour is still covered by a test.

## Non-functional requirements

- **NFR-1** [Performance]: The HTML page polls game state every 2000 ms, and an opponent's accepted shot result is visible to the other player's browser within 3000 ms under normal localhost or trusted-LAN conditions.
- **NFR-2** [Security]: 100% of game-specific API actions require a valid per-player token; missing or invalid tokens return HTTP 401 and 0 state changes. Out-of-turn actions return HTTP 409 and 0 state changes.
- **NFR-3** [Privacy/GDPR]: Player tokens appear 0 times in any response to the other player, in the served HTML page, or in server logs; tokens are stored server-side and redacted from all log output.
- **NFR-4** [Availability]: After a server process restart, 100% of in-progress games retain their fleets, shots, current turn, status, winner and player tokens from the SQLite file, with 0 lost in-progress games.
- **NFR-5** [Security]: The service operates over plain HTTP on localhost or a trusted local network only; TLS is not required. Default bind address is 127.0.0.1 unless explicitly configured for a trusted LAN.
- **NFR-6** [Usability]: A player can complete create, join, fleet placement, firing, state viewing and resigning through one HTML page without manual refresh; opponent move visibility requires no more than 3000 ms after the shot.
- **NFR-7** [Security]: Concurrent mutating requests for the same game are serialized by SQLite transactions so that exactly 1 conflicting request succeeds and 1 conflicting request fails with HTTP 409, with 0 double-applied shots and 0 lost updates.
- **NFR-8** [Availability]: All games are retained indefinitely in the SQLite file in this version: automatic deletion count is 0, and finished or abandoned games remain present after restart.
- **NFR-9** [Usability]: A player can produce a complete valid fleet either with one click on 'Random fleet' or by entering five ships manually, and can see the resulting placement on their own grid before submitting; 100% of fleets generated by the button satisfy the server's placement rules, and fleet placement requires no page reload.
- **NFR-10** [Usability]: 100% of accepted shots produce a textual result message for the shooter and an incoming-result message for the defender, and 100% of sunk ships have all their cells marked as sunk on both grids; player identity and the win/loss message are always shown, and the Resign button is visible in 0 finished games. All of this updates within the 3000 ms polling bound without a manual page reload.
- **NFR-11** [Usability]: The v1.1.0 changes are strictly additive: 0 existing API endpoints, request shapes, response fields, status codes or error formats are removed or changed, so existing clients continue to work unchanged.
- **NFR-12** [Usability]: On the player's own grid, 100% of the cells of every own ship whose status is 'sunk' are rendered with the sunk style (0 sunk own ships show only the final-shot cell as sunk), and this own-grid rendering logic is verified by an automated test that asserts per-cell styles rather than page text; the enemy-grid rendering is unchanged.

## Clarification questions

- **Q1** [Scope] What should happen to a game in which one player never places a fleet or stops responding: is there a timeout that ends or forfeits the game, or does the game remain open indefinitely?
  - Answer: No timeout. A game stays open until it is won or one of the players resigns; add a resign action that ends the game and makes the other player the winner.
- **Q2** [Data Persistence] How long must finished and abandoned games be retained in the SQLite file, and is automatic deletion of old games required?
  - Answer: Keep all games; no automatic deletion is needed for this version.
- **Q3** [Error Handling] When two requests for the same game arrive concurrently (for example both players fire at the same moment), must exactly one be accepted and the other rejected with the game state left unchanged?
  - Answer: Yes. Every action on a game runs in one SQLite transaction; exactly one of two concurrent shots is accepted and the other gets a 409 'not your turn' with the game unchanged.
- **Q4** [NFR] What is the maximum acceptable delay between one player's shot and the opponent seeing its result in the browser?
  - Answer: The page polls every 2 seconds, so the opponent sees a shot within about 3 seconds.
- **Q5** [Privacy] Is the game only ever run on localhost or a trusted local network over plain HTTP, or must secret tokens and game data be protected in transit?
  - Answer: Localhost or a trusted local network over plain HTTP only. No TLS. Tokens must still never be shown to the other player or written to logs.

_Status: approved; ambiguous: False_
