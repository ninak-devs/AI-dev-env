# System Design and Architecture

## 1. Requirements summary

### User requirements

- UR-1: A player must be able to create a two-player Sea Battle game and receive a short join code, and a second player must be able to join that same game from another browser using the code.
- UR-2: Each player must be able to place a fleet of one length-5, one length-4, two length-3 and one length-2 ship on their own 10x10 grid, with horizontal or vertical orientation, inside the grid, and without overlap; ships may touch.
- UR-3: Once both fleets are placed, players must take turns firing at opponent cells and receive hit, miss, or sunk-with-length results, with duplicate shots at the same cell rejected and the turn passing after every accepted shot.
- UR-4: The first player to sink the entire enemy fleet must win and the game must end; a resign action must end the game and make the other player the winner; no timeout may end a game.
- UR-5: A player must only see their own ships and the results of their own shots, never the opponent's ship positions, and every game action must require the player's secret token so nobody can peek or shoot out of turn.
- UR-6: All games must be stored in a local SQLite file so in-progress games survive a server restart, and all games must be retained without automatic deletion.
- UR-7: Every mutating game action must be executed in a single SQLite transaction so concurrent actions are serialized, exactly one conflicting action is accepted, and the other is rejected with 409 and no state change.
- UR-8: The system must provide a JSON HTTP API and one simple HTML page that polls for opponent moves every 2 seconds, using only the Python standard library and plain HTTP on localhost or a trusted local network.
- UR-9: The HTML page must let each player build their fleet either with a 'Random fleet' button that generates a valid random placement in the browser and shows it on the player's own grid before submission, or by entering each ship manually with a start cell and orientation; the server must still validate every submitted fleet as specified.

### System requirements

- **REQ-1.1 (Create game and issue join code)**: POST /api/games creates a new game. The response is JSON containing a unique game_id, a short join_code of exactly 6 uppercase alphanumeric characters [A-Z0-9], and a player_token for the creator. The creator is stored as player 1. The initial game status is waiting_for_opponent. The join_code must not equal the player_token.
- **REQ-1.2 (Join game by code)**: POST /api/games/{join_code}/join joins the second player to the game identified by join_code. On success it returns HTTP 200 with game_id and a new player_token for player 2, and changes game status to waiting_for_fleets. Unknown join_code returns HTTP 404. A game that already has two players returns HTTP 409. A request cannot create a third player.
- **REQ-1.3 (Token authentication for every game action)**: After creation or joining, every game-specific API request must include the requesting player's player_token. Missing or invalid tokens return HTTP 401 and do not modify state. A token is valid for exactly one player in exactly one game. The server must not return another player's token in any response and must not write player tokens to logs or the HTML page.
- **REQ-2.1 (Fleet composition and placement validity)**: Each player's fleet consists of exactly five ships with lengths 5, 4, 3, 3 and 2 on a 10x10 grid with rows and columns numbered 0 through 9. Each ship occupies contiguous cells in one row or one column. Every ship cell must be inside the grid. No two ships may occupy the same cell. Ships are allowed to touch. The fleet must contain exactly the specified multiset of lengths.
- **REQ-2.2 (Atomic fleet placement)**: POST /api/games/{game_id}/fleet with a valid player_token submits the complete fleet for that player as a list of five ships. Validation is all-or-nothing: if any ship is invalid, HTTP 400 is returned and the player's stored fleet is unchanged. Submitting a fleet twice for the same player returns HTTP 409. A player may place only their own fleet.
- **REQ-2.3 (Game activation when both fleets are placed)**: When both players have submitted valid fleets, the game status changes to active and the creator (player 1) has the first turn. No shot is accepted before both fleets are placed.
- **REQ-2.4 (Random fleet generation in the browser)**: The HTML page provides a control labelled 'Random fleet' that generates a complete fleet of lengths 5, 4, 3, 3 and 2 entirely in browser JavaScript. Each generated ship is contiguous, horizontal or vertical, inside the 10x10 grid, and no two ships overlap; ships may touch. The generated placement is displayed on the player's own grid before submission and is not sent to the server until the player explicitly submits the fleet. The server continues to validate every submitted fleet as specified in REQ-2.1 and REQ-2.2.
- **REQ-2.5 (Manual ship entry for fleet placement)**: The HTML page allows the player to enter each of the five ships manually by specifying a start cell (row and column in 0..9) and an orientation (horizontal or vertical). Each entered ship is displayed on the player's own grid. The page prevents submission until all five ships of the required lengths have been entered and pass the same placement rules as REQ-2.1. Client-side validation is advisory only; the server remains authoritative and still validates every submitted fleet.
- **REQ-3.1 (Fire validation)**: POST /api/games/{game_id}/fire with a valid player_token and target row and column fires at the opponent grid. The game must be active, the requester must be the current player, the cell must be within row 0..9 and column 0..9, and the player must not have fired at that same target cell before. Missing or invalid token returns HTTP 401. Out-of-turn, inactive-game, out-of-bounds or duplicate-cell requests return HTTP 409 or HTTP 400 respectively and leave state unchanged.
- **REQ-3.2 (Hit, miss, and sunk-with-length results)**: When an accepted shot targets a cell with no enemy ship, the result is miss. When it targets an enemy ship cell and at least one other cell of that ship remains unhit, the result is hit. When it targets the last unhit cell of an enemy ship, the result is sunk and the response includes the sunk ship's length. The response includes the target row, column, result, and for sunk also ship_length.
- **REQ-3.3 (Duplicate shots are rejected)**: For each player and game, a target cell may be fired at successfully at most once. Any later shot by the same player at an already-targeted cell is rejected and does not change the turn, shot history, or game status.
- **REQ-3.4 (Turn passes after every accepted shot)**: After every accepted shot, including miss, hit, and sunk, the current turn switches to the other player unless that shot has just won the game.
- **REQ-3.5 (Win when entire enemy fleet is sunk)**: After an accepted shot, if all cells of all five opponent ships have been hit, the game status becomes finished, the shooter is recorded as winner, and the response indicates game over. After finishing, no further fire or resign actions are accepted.
- **REQ-4.1 (Private view of each player's state)**: GET /api/games/{game_id}/state with a valid player_token returns that player's own fleet coordinates, the player's own shot results including row, column, result and sunk ship lengths, the current turn, and game status. It must not include the opponent's ship coordinates or any representation that directly reveals unhit opponent ship positions.
- **REQ-4.2 (No peeking or shooting out of turn)**: A player token authorizes only that player's own actions. A player cannot read the opponent's private fleet, place the opponent's fleet, fire on the opponent's behalf, or fire when it is not their turn. Such requests are rejected with HTTP 401, HTTP 403, or HTTP 409 as appropriate and leave state unchanged.
- **REQ-5.1 (Resign action)**: POST /api/games/{game_id}/resign with a valid player_token is allowed when the game has two players and status is waiting_for_fleets or active. It immediately changes status to finished and records the other player as winner. Resigning a game with fewer than two players or an already finished game returns HTTP 409 and leaves state unchanged.
- **REQ-5.2 (No timeout or automatic forfeit)**: The server must not contain any timeout, inactivity timer, scheduled task, or request-based rule that ends, forfeits, or otherwise changes a game because of elapsed time. A game remains in waiting_for_opponent, waiting_for_fleets, or active indefinitely until it is won or a player resigns.
- **REQ-6.1 (SQLite persistence of all game state)**: The server stores games, players, join codes, player tokens, fleet ship coordinates, shot history, current turn, status, and winner in a local SQLite database file. On startup the server opens the existing database file and reconstructs game state from it. A server restart must not lose an in-progress game.
- **REQ-6.2 (Retain all games without automatic deletion)**: The server must not automatically delete finished, abandoned, waiting, or active games. No cleanup job, TTL, or retention limit may remove game records in this version.
- **REQ-6.3 (Transactional concurrency for game actions)**: Every mutating game action is executed inside one SQLite transaction that reads the current game state, validates the action, writes the result, and commits. If two requests for the same game conflict, exactly one transaction succeeds and the other observes the updated state and is rejected with HTTP 409 'not your turn' or the appropriate conflict response, with no partial or double state change.
- **REQ-7.1 (JSON HTTP API)**: The server exposes HTTP endpoints for creating a game, joining a game, placing a fleet, firing, reading state and resigning. All API responses use Content-Type application/json and error responses are JSON objects containing at least an error code and message. The API is implemented with the Python standard library.
- **REQ-7.2 (Single HTML page with 2-second polling)**: GET / serves one HTML page. The page uses browser JavaScript to poll the player's game state endpoint every 2000 milliseconds and updates the display of the player's own fleet, own shot results, current turn, game status and winner when finished. The page must not expose either player's token in shared or opponent-visible content.
- **REQ-7.3 (Python standard library only)**: The implementation must run with the Python standard library only. No third-party packages, frameworks, database drivers, or frontend build tools may be required. SQLite access uses the standard library sqlite3 module and the HTTP server uses the standard library.
- **REQ-7.4 (Fleet placement controls on the single HTML page)**: The single HTML page served at GET / includes the fleet placement controls required by REQ-2.4 and REQ-2.5: a 'Random fleet' button and manual start-cell/orientation inputs for each of the five ships. The page renders the player's own 10x10 grid and shows the current candidate fleet on it before submission. Submitting the fleet sends the five ships to POST /api/games/{game_id}/fleet with the player's token. The page must not display the opponent's ships or token.

### Non-functional requirements

- **NFR-1** [Performance]: The HTML page polls game state every 2000 ms, and an opponent's accepted shot result is visible to the other player's browser within 3000 ms under normal localhost or trusted-LAN conditions.
- **NFR-2** [Security]: 100% of game-specific API actions require a valid per-player token; missing or invalid tokens return HTTP 401 and 0 state changes. Out-of-turn actions return HTTP 409 and 0 state changes.
- **NFR-3** [Privacy/GDPR]: Player tokens appear 0 times in any response to the other player, in the served HTML page, or in server logs; tokens are stored server-side and redacted from all log output.
- **NFR-4** [Availability]: After a server process restart, 100% of in-progress games retain their fleets, shots, current turn, status, winner and player tokens from the SQLite file, with 0 lost in-progress games.
- **NFR-5** [Security]: The service operates over plain HTTP on localhost or a trusted local network only; TLS is not required. Default bind address is 127.0.0.1 unless explicitly configured for a trusted LAN.
- **NFR-6** [Usability]: A player can complete create, join, fleet placement, firing, state viewing and resigning through one HTML page without manual refresh; opponent move visibility requires no more than 3000 ms after the shot.
- **NFR-7** [Security]: Concurrent mutating requests for the same game are serialized by SQLite transactions so that exactly 1 conflicting request succeeds and 1 conflicting request fails with HTTP 409, with 0 double-applied shots and 0 lost updates.
- **NFR-8** [Availability]: All games are retained indefinitely in the SQLite file in this version: automatic deletion count is 0, and finished or abandoned games remain present after restart.
- **NFR-9** [Usability]: A player can produce a complete valid fleet either with one click on 'Random fleet' or by entering five ships manually, and can see the resulting placement on their own grid before submitting; 100% of fleets generated by the button satisfy the server's placement rules, and fleet placement requires no page reload.

---

## 2. Architectural decisions

| ID | Title | Decision | Rationale |
| :--- | :--- | :--- | :--- |
| AD-1 | No external services: everything lives inside the system boundary | The Sea Battle system is a single Python standard-library process that serves the HTML page and the JSON API and owns the SQLite file. There is no AI/LLM provider, no payment provider, no message broker and no cloud database; therefore no actor other than the two players appears outside the system boundary in the use case diagram, and the SQLite file is an internal artifact of the server node in the deployment diagram. | REQ-7.3 and UR-8 forbid third-party packages and require a single standard Python command to start the game; REQ-6.1 requires the game state to live in a local SQLite file. Any external service would add a network dependency, a second failure domain and a place where player tokens or fleet coordinates could leak, contradicting NFR-3 (tokens appear 0 times outside the server) and NFR-5 (plain HTTP on localhost or a trusted LAN only). Keeping the whole system in one process also keeps the shot-to-visibility latency well inside the 3000 ms budget of NFR-1. |
| AD-2 | Per-player secret token as the only authorization mechanism, enforced before any business logic | Every game-specific request carries the caller's player_token; TokenAuthenticator resolves it to exactly one (game, player) pair before GameService is invoked. This holds for all four authenticated actions - fleet placement, fire, state polling and resign - and for both players. Missing or unknown tokens yield HTTP 401 with no state change, and a token can never address the other player's fleet, turn or private view. | REQ-1.3, REQ-4.2 and NFR-2 demand that 100% of game actions require a valid per-player token and that out-of-turn or cross-player actions change nothing. Authenticating before validation means a rejected request cannot even reach the transaction that would mutate state, which is what makes the '0 state changes' acceptance criteria of REQ-1.3 and REQ-4.2 hold. Tokens are never echoed to the other player, never rendered into the HTML page and are redacted from logs (NFR-3). |
| AD-3 | One SQLite transaction per mutating action, with the read-validate-write cycle inside it | Create, join, place-fleet, fire and resign each open a single SQLite transaction (BEGIN IMMEDIATE), read the current game row, validate the action against that snapshot, write the result and commit. A game row starts with exactly one player (waiting_for_opponent) and gains the second player only through the join transaction, so the Game-to-Player association is 1..2. Conflicting concurrent requests serialize: exactly one commits, the loser re-reads the updated state and is rejected with HTTP 409. | REQ-6.3, REQ-7 and NFR-7 require exactly one of two simultaneous shots to be accepted, exactly one new shot row, the turn advanced exactly once and no partial or double state change. Doing validation outside the transaction would allow two readers to both see 'your turn' and both write, breaking REQ-3.4 and REQ-3.3. SQLite's file locking is the only concurrency primitive available under the standard-library-only constraint of REQ-7.3. |
| AD-4 | Privacy by projection: the state endpoint serializes only the caller's own fleet and own shots | GameRepository never returns opponent ship coordinates to the API layer for a state request; the response is built from the caller's ships plus the caller's own shot history (row, column, result, sunk length), the current turn, the status and the winner. Opponent ships are read only inside BattleResolver during a fire transaction and are never serialized outward. | REQ-4.1 and UR-5 state that a player must only ever see their own ships and the results of their own shots. Building the response from a whitelist projection rather than filtering a full game object makes the leak impossible by construction, and it also satisfies the acceptance criterion that no representation directly revealing unhit opponent ship positions is present. The sunk-with-length result of REQ-3.2 is still delivered because it is part of the shooter's own shot history. |
| AD-5 | Fleet generation runs in the browser, the server stays the single authority on fleet validity | The 'Random fleet' button and the manual start-cell/orientation inputs build the candidate fleet entirely in browser JavaScript and render it on the player's own grid; nothing is sent until the player submits. The submitted five ships are then re-validated by FleetValidator inside the placement transaction, all-or-nothing, for player A and player B alike; the game only becomes active when both validated fleets are stored. | REQ-2.4 and REQ-2.5 require client-side generation and advisory client validation, while REQ-2.1 and REQ-2.2 require the server to reject any invalid fleet with HTTP 400 and store no partial fleet. Duplicating the rules on both sides is deliberate: the client copy gives instant feedback and satisfies NFR-9 (one click, no page reload), and the server copy is the only one that is trusted, so a tampered or buggy browser cannot corrupt a game. This keeps the round trip out of the placement loop and preserves the 3000 ms interaction budget of NFR-1. |

### Consistency audit

- Consistent: False
- Checks performed: 9
  - Traced every system requirement REQ-1.1 through REQ-7.4 to at least one use case and to a behavioural path in the Activity and/or Sequence diagram; all 24 requirements have a use case and a path.
  - Rule 1 (guards): compared the token-valid, join-code-found/fewer-than-two-players, fleet-valid/not-already-placed, both-fleets-placed, active-and-my-turn, in-bounds, duplicate-cell, all-17-cells-hit and resignable guards across the Activity, State Machine and Sequence diagrams; the guard conditions and the 400/401/404/409 outcomes agree.
  - Rule 2 (participants): checked every Sequence lifeline (ApiHandler, TokenAuthenticator, GameService, FleetValidator, BattleResolver, GameRepository) against the Component and Class diagrams, and checked that WebPage, the server components and SqliteAdapter are placed on the deployment nodes.
  - Rule 3 (data paths): checked the state projection for opponent-ship leakage, token handling in responses/HTML/logs, plain HTTP on 127.0.0.1, the 2000 ms poll against the 3000 ms NFR-1 budget, and SQLite persistence of games, players, ships and shots.
  - Rule 4 (state/enum): compared the State Machine states word for word with GameStatus, PlayerStatus and ShipStatus, and confirmed that Game, Player and Ship - the only entities carrying a status enumeration - are all modelled.
  - Rule 5 (actors): confirmed that Player (Creator) and Player (Joiner) appear as Activity lanes and as Sequence lifelines, and that both reach join, fleet placement, fire, state and resign.
  - Checked that every decision node in the Activity diagram and every alt in the Sequence diagram has an unhappy path (400/401/404/409).
  - Checked the Game-to-Player multiplicity (1..2) against REQ-1.1/REQ-1.2 and the Player lifecycle against the fleet-placement and resign flows.
  - Checked that the win condition (17 cells = 5+4+3+3+2) is expressed identically in the Activity, State Machine and Sequence diagrams.

Issues:
- Fleet placement before the opponent joins: the Activity diagram lets the creator go A2 create -> A3 -> A4 build fleet -> A8 submit -> S1 while the game is still waiting_for_opponent, and S9 then sets the status to waiting_for_fleets. The State Machine only allows waiting_for_opponent -> waiting_for_fleets on 'second player joins', REQ-1.2 ties that status to the join, and the Sequence diagram's fleet flow does not change the status when only one fleet is placed. The three diagrams therefore disagree on the status after a single fleet placement, and a one-player game could reach waiting_for_fleets.
- Winner missing from the polling data path: the Activity diagram's A18/B18 'Show winner and final boards' is reached from polling (A13/B17) when the game ends by resignation, and REQ-7.2 requires the page to display the winner, but the Sequence diagram's state read/response is only 'own ships + own shots + turn + status' with no winner field, so the polled state cannot supply the winner.

Suggestions:
- Route the 401 outcomes of fleet, fire and resign (S3, S22, S32) to the 401 nodes A22/B25, or relabel A10/A16/B13/B22, so the displayed error matches the HTTP status; currently only the state 401 uses the 401 node.
- After a 409 'fleet already placed' (S6), A10/B13 loop back to fleet building (A4/B7); route that case to polling instead so the player is not asked to rebuild an already-stored fleet.
- The winning shot goes S27 -> A18/B18 directly, bypassing A15/A17/B21/B23, so the shooter never sees the hit/sunk-with-length result of the winning shot; consider showing the result before the winner screen.
- Add a server-lane node for POST /api/games (create) in the Activity diagram; A2 'Create game' currently has no server counterpart, although the Sequence diagram models it.
- Add a concurrency scenario to the Sequence diagram (two simultaneous fire requests, one 200 and one 409) to make REQ-6.3/NFR-7 visible, and a startup/reload path for REQ-6.1.
- Show the server components (ApiHandler, TokenAuthenticator, GameService, FleetValidator, BattleResolver, GameRepository, SqliteAdapter) nested inside the sea_battle_server.py artifact in the Deployment diagram so the component-to-deployment mapping is explicit.
- Clarify the Player B state response label 'opponent shot result visible' - AD-4 and REQ-4.1 define the projection as the caller's own fleet and own shots; if damage to the caller's own ships is intended, state it explicitly.
- Add a use case (or a note on UC11) for indefinite retention (REQ-6.2) and for the transactional serialization guarantee (REQ-6.3), which currently have no use-case counterpart.
- Model the client-side submission gate of REQ-2.5 (no submission until five valid ships are entered) as a decision node before A8/B11.
- Consider adding a state version or ETag to the polling endpoint so the browser can skip re-rendering unchanged state; this is an optimisation, not a requirement.

---

## 3. UML models

### 3.1 Use Case Diagram

```mermaid
flowchart LR
    Creator(["Player (Creator)"])
    Joiner(["Player (Joiner)"])
    subgraph SystemBoundary["Sea Battle System"]
        UC1(["Create Game and Get Join Code"])
        UC2(["Join Game by Code"])
        UC3(["Place Fleet"])
        UC4(["Generate Random Fleet"])
        UC5(["Enter Ships Manually"])
        UC6(["Fire at Cell"])
        UC7(["View Own Game State"])
        UC8(["Resign Game"])
        UC9(["Detect Win and End Game"])
        UC10(["Authenticate Player Token"])
        UC11(["Persist Game State"])
    end
    Creator --> UC1
    Creator --> UC3
    Creator --> UC6
    Creator --> UC7
    Creator --> UC8
    Joiner --> UC2
    Joiner --> UC3
    Joiner --> UC6
    Joiner --> UC7
    Joiner --> UC8
    UC4 -.->|"<<extend>>"| UC3
    UC5 -.->|"<<extend>>"| UC3
    UC3 -.->|"<<include>>"| UC10
    UC6 -.->|"<<include>>"| UC10
    UC7 -.->|"<<include>>"| UC10
    UC8 -.->|"<<include>>"| UC10
    UC6 -.->|"<<include>>"| UC9
    UC1 -.->|"<<include>>"| UC11
    UC2 -.->|"<<include>>"| UC11
    UC3 -.->|"<<include>>"| UC11
    UC6 -.->|"<<include>>"| UC11
    UC8 -.->|"<<include>>"| UC11
```

### 3.2 Activity Diagram

```mermaid
flowchart TD
    subgraph BrowserA["Player A Browser (User)"]
        A1["Open HTML page"] --> A2["Create game"]
        A2 --> A3["Show join code and own 10x10 grid"]
        A3 --> A4{"How to build the fleet?"}
        A4 -->|random| A5["Click 'Random fleet': generate valid fleet in browser JS"]
        A4 -->|manual| A6["Enter start cell and orientation for 5 ships"]
        A5 --> A7["Render candidate fleet on own grid"]
        A6 --> A7
        A7 --> A8["Submit fleet to server"]
        A8 --> S1
        A9{"Fleet accepted?"}
        A9 -->|no| A10["Show 400/409 error, keep candidate fleet"]
        A10 --> A4
        A9 -->|yes| A11["Poll own state every 2000 ms"]
        A11 --> S50
        A23["Render own fleet, own shots, turn, status"] --> A12{"Game active and my turn?"}
        A12 -->|yes| A14["Choose target cell and fire"]
        A14 --> S20
        A12 -->|no| A13{"Game finished?"}
        A13 -->|yes| A18["Show winner and final boards"]
        A13 -->|no| A21{"Resign chosen?"}
        A21 -->|yes| A19["Send resign request"]
        A19 --> S30
        A21 -->|no| A11
        A15{"Shot accepted?"}
        A15 -->|no| A16["Show 409/400 error, no state change"]
        A16 --> A11
        A15 -->|yes| A17["Show hit / miss / sunk-with-length"]
        A17 --> A13
        A20["Show finished: opponent wins"]
        A22["Show 401 error: token missing or invalid"]
        A22 --> A11
    end
    subgraph Server["Server (API + SQLite)"]
        S40["Read game by join code"] --> S41{"Code found and fewer than two players?"}
        S41 -->|no| S42["HTTP 404 unknown code / 409 game full, no state change"]
        S42 --> B5
        S41 -->|yes| S43["Insert player 2, status waiting_for_fleets, commit"]
        S43 --> B4
        S1["Authenticate token for fleet request"] --> S2{"Token valid?"}
        S2 -->|no| S3["HTTP 401, no state change"]
        S3 --> A10
        S3 --> B13
        S2 -->|yes| S4["Validate fleet: lengths 5,4,3,3,2, inside grid, no overlap"]
        S4 --> S5{"Fleet valid and not already placed?"}
        S5 -->|no| S6["HTTP 400 invalid / 409 already placed, no fleet stored"]
        S6 --> A10
        S6 --> B13
        S5 -->|yes| S7["Store 5 ships in one transaction"]
        S7 --> S8{"Both fleets placed?"}
        S8 -->|no| S9["Status waiting_for_fleets"]
        S9 --> A9
        S9 --> B12
        S8 -->|yes| S10["Status active, creator has first turn"]
        S10 --> A9
        S10 --> B12
        S50["Authenticate token for state request"] --> S51{"Token valid?"}
        S51 -->|no| S52["HTTP 401, no state change"]
        S52 --> A22
        S52 --> B25
        S51 -->|yes| S53["Read own ships + own shots + turn + status (never opponent ships)"]
        S53 --> A23
        S53 --> B26
        S20["Authenticate token for fire request"] --> S21{"Token valid?"}
        S21 -->|no| S22["HTTP 401, no state change"]
        S22 --> A16
        S22 --> B22
        S21 -->|yes| S23{"Active AND my turn AND in bounds AND cell not already targeted?"}
        S23 -->|no| S24["HTTP 409 (turn/duplicate) or 400 (bounds), no state change"]
        S24 --> A16
        S24 --> B22
        S23 -->|yes| S25["Resolve shot: miss / hit / sunk with ship length"]
        S25 --> S26{"All 17 enemy ship cells hit?"}
        S26 -->|yes| S27["Status finished, shooter recorded as winner"]
        S27 --> A18
        S27 --> B18
        S26 -->|no| S28["Switch turn to other player, commit transaction"]
        S28 --> A15
        S28 --> B21
        S30["Authenticate token for resign request"] --> S31{"Token valid?"}
        S31 -->|no| S32["HTTP 401, no state change"]
        S32 --> A16
        S32 --> B22
        S31 -->|yes| S33{"Two players AND game not finished?"}
        S33 -->|no| S34["HTTP 409, no state change"]
        S34 --> A16
        S34 --> B22
        S33 -->|yes| S35["Status finished, other player recorded as winner"]
        S35 --> A20
        S35 --> B24
    end
    subgraph BrowserB["Player B Browser (User)"]
        B1["Open HTML page"] --> B2["Enter join code"]
        B2 --> B3["Submit join request"]
        B3 --> S40
        B4{"Join accepted?"}
        B4 -->|no| B5["Show 404/409 error"]
        B5 --> B2
        B4 -->|yes| B6["Show own 10x10 grid"]
        B6 --> B7{"How to build the fleet?"}
        B7 -->|random| B8["Click 'Random fleet': generate valid fleet in browser JS"]
        B7 -->|manual| B9["Enter start cell and orientation for 5 ships"]
        B8 --> B10["Render candidate fleet on own grid"]
        B9 --> B10
        B10 --> B11["Submit fleet to server"]
        B11 --> S1
        B12{"Fleet accepted?"}
        B12 -->|no| B13["Show 400/409 error, keep candidate fleet"]
        B13 --> B7
        B12 -->|yes| B14["Poll own state every 2000 ms"]
        B14 --> S50
        B26["Render own fleet, own shots, turn, status"] --> B15{"Game active and my turn?"}
        B15 -->|yes| B16["Choose target cell and fire"]
        B16 --> S20
        B15 -->|no| B17{"Game finished?"}
        B17 -->|yes| B18["Show winner and final boards"]
        B17 -->|no| B19{"Resign chosen?"}
        B19 -->|yes| B20["Send resign request"]
        B20 --> S30
        B19 -->|no| B14
        B21{"Shot accepted?"}
        B21 -->|no| B22["Show 409/400 error, no state change"]
        B22 --> B14
        B21 -->|yes| B23["Show hit / miss / sunk-with-length"]
        B23 --> B17
        B24["Show finished: opponent wins"]
        B25["Show 401 error: token missing or invalid"]
        B25 --> B14
    end
```

### 3.3 Class Diagram

```mermaid
classDiagram
    class Game {
        +String gameId
        +String joinCode
        +GameStatus status
        +int currentTurnPlayerNumber
        +int winnerPlayerNumber
        +create() Game
        +join(joinCode) Player
        +fire(playerId, row, col) Shot
        +resign(playerId) void
        +isFinished() bool
    }
    class Player {
        +String playerId
        +String token
        +int playerNumber
        +PlayerStatus status
        +placeFleet(ships) void
        +hasFleet() bool
    }
    class Ship {
        +String shipId
        +int length
        +int startRow
        +int startCol
        +String orientation
        +ShipStatus status
        +cells() List
        +isSunk() bool
    }
    class Shot {
        +String shotId
        +int targetRow
        +int targetCol
        +ShotResult result
        +int shipLength
        +String firedAt
        +resolve(opponentShips) ShotResult
    }
    class GameStatus {
        <<enumeration>>
        waiting_for_opponent
        waiting_for_fleets
        active
        finished
    }
    class PlayerStatus {
        <<enumeration>>
        joined
        fleet_placed
    }
    class ShipStatus {
        <<enumeration>>
        afloat
        sunk
    }
    class ShotResult {
        <<enumeration>>
        miss
        hit
        sunk
    }
    Game "1" --> "1..2" Player : has participants
    Game "1" --> "0..*" Shot : records shot history
    Player "1" --> "0..*" Ship : owns fleet
    Player "1" --> "0..*" Shot : fires
    Shot "0..*" --> "0..1" Ship : sinks when result is sunk
    Game --> "1" GameStatus : status
    Player --> "1" PlayerStatus : status
    Ship --> "1" ShipStatus : status
    Shot --> "1" ShotResult : result
```

### 3.4 State Machine Diagram

```mermaid
stateDiagram-v2
    %% entities: Game, Player, Ship
    %% Game
    [*] --> waiting_for_opponent : create game
    waiting_for_opponent --> waiting_for_fleets : second player joins with valid join code
    waiting_for_fleets --> active : both fleets placed
    waiting_for_fleets --> finished : a player resigns
    active --> finished : all 17 enemy ship cells hit
    active --> finished : a player resigns
    finished --> [*]
    %% Player
    [*] --> joined : create game or join game
    joined --> fleet_placed : valid complete fleet stored in one transaction
    fleet_placed --> fleet_placed : fires, is fired at, or resigns (player stays in fleet_placed)
    %% Ship
    [*] --> afloat : fleet placed
    afloat --> sunk : last unhit cell of the ship is hit
    sunk --> [*]
```

### 3.5 Sequence Diagram

```mermaid
sequenceDiagram
    actor A as Player A Browser
    participant API as ApiHandler
    participant AUTH as TokenAuthenticator
    participant SVC as GameService
    participant FV as FleetValidator
    participant BR as BattleResolver
    participant REPO as GameRepository
    actor B as Player B Browser

    A->>API: POST /api/games
    API->>SVC: createGame()
    SVC->>REPO: BEGIN IMMEDIATE; insert game (waiting_for_opponent) + player 1; COMMIT
    REPO-->>SVC: gameId, joinCode, tokenA
    SVC-->>API: created
    API-->>A: 200 JSON {game_id, join_code, player_token}

    B->>API: POST /api/games/{join_code}/join
    API->>SVC: joinGame(joinCode)
    SVC->>REPO: BEGIN IMMEDIATE; read game by join_code
    alt join code unknown
        REPO-->>SVC: not found
        SVC-->>API: error 404
        API-->>B: 404 JSON error, no game created
    else game already has two players
        REPO-->>SVC: two players present
        SVC-->>API: error 409
        API-->>B: 409 JSON error, state unchanged
    else joined
        SVC->>REPO: insert player 2; status=waiting_for_fleets; COMMIT
        REPO-->>SVC: gameId, tokenB
        API-->>B: 200 JSON {game_id, player_token}
    end

    A->>API: POST /api/games/{id}/fleet (tokenA, 5 ships)
    API->>AUTH: authenticate(gameId, tokenA)
    alt token missing or invalid
        AUTH-->>API: rejected
        API-->>A: 401 JSON error, no state change
    else token valid
        AUTH-->>API: player A
        API->>SVC: placeFleet(playerA, ships)
        SVC->>FV: validate(ships)
        alt fleet invalid (lengths, bounds, overlap)
            FV-->>SVC: violations
            SVC-->>API: error 400
            API-->>A: 400 JSON error, no partial fleet stored
        else fleet valid
            FV-->>SVC: ok
            SVC->>REPO: BEGIN IMMEDIATE; read game + player A fleet
            alt player A fleet already placed
                REPO-->>SVC: fleet present
                SVC-->>API: conflict 409
                API-->>A: 409 JSON error, stored fleet unchanged
            else first placement
                SVC->>REPO: insert 5 ships; if both fleets placed -> status=active, currentTurn=player1; COMMIT
                REPO-->>SVC: committed
                API-->>A: 200 JSON {status}
            end
        end
    end

    B->>API: POST /api/games/{id}/fleet (tokenB, 5 ships)
    API->>AUTH: authenticate(gameId, tokenB)
    alt token missing or invalid
        AUTH-->>API: rejected
        API-->>B: 401 JSON error, no state change
    else token valid
        AUTH-->>API: player B
        API->>SVC: placeFleet(playerB, ships)
        SVC->>FV: validate(ships)
        alt fleet invalid (lengths, bounds, overlap)
            FV-->>SVC: violations
            SVC-->>API: error 400
            API-->>B: 400 JSON error, no partial fleet stored
        else fleet valid
            FV-->>SVC: ok
            SVC->>REPO: BEGIN IMMEDIATE; read game + player B fleet
            alt player B fleet already placed
                REPO-->>SVC: fleet present
                SVC-->>API: conflict 409
                API-->>B: 409 JSON error, stored fleet unchanged
            else first placement
                SVC->>REPO: insert 5 ships; if both fleets placed -> status=active, currentTurn=player1; COMMIT
                REPO-->>SVC: committed
                API-->>B: 200 JSON {status}
            end
        end
    end

    loop every 2000 ms
        A->>API: GET /api/games/{id}/state (tokenA)
        API->>AUTH: authenticate(gameId, tokenA)
        alt token missing or invalid
            AUTH-->>API: rejected
            API-->>A: 401 JSON error, no state change
        else token valid
            AUTH-->>API: player A
            API->>REPO: read own ships + own shots + turn + status
            REPO-->>API: private projection for player A
            API-->>A: 200 JSON (own fleet, own shots, no opponent ship coordinates)
        end
    end

    A->>API: POST /api/games/{id}/fire (tokenA, row, col)
    API->>AUTH: authenticate(gameId, tokenA)
    alt token missing or invalid
        AUTH-->>API: rejected
        API-->>A: 401 JSON error, no state change
    else token valid
        AUTH-->>API: player A
        API->>SVC: fire(playerA, row, col)
        SVC->>REPO: BEGIN IMMEDIATE; read status, currentTurn, shot history
        REPO-->>SVC: current game state
        alt game not active or not player A's turn
            SVC-->>API: conflict 409
            API-->>A: 409 JSON error 'not your turn', no state change
        else cell already targeted by player A
            SVC-->>API: conflict 409
            API-->>A: 409 JSON error, no shot recorded, turn unchanged
        else target outside row/column 0..9
            SVC-->>API: error 400
            API-->>A: 400 JSON error, no shot recorded
        else accepted
            SVC->>BR: resolve(targetRow, targetCol, opponentShips)
            BR-->>SVC: miss | hit | sunk(shipLength)
            SVC->>REPO: insert shot; if all 17 enemy cells hit -> finished + winner else switch turn; COMMIT
            REPO-->>SVC: committed
            API-->>A: 200 JSON {result, ship_length?}
        end
    end

    B->>API: GET /api/games/{id}/state (tokenB)
    API->>AUTH: authenticate(gameId, tokenB)
    alt token missing or invalid
        AUTH-->>API: rejected
        API-->>B: 401 JSON error, no state change
    else token valid
        AUTH-->>API: player B
        API->>REPO: read own ships + own shots + turn + status
        REPO-->>API: private projection for player B
        API-->>B: 200 JSON (own fleet, own shots, opponent shot result visible)
    end

    A->>API: POST /api/games/{id}/resign (tokenA)
    API->>AUTH: authenticate(gameId, tokenA)
    alt token missing or invalid
        AUTH-->>API: rejected
        API-->>A: 401 JSON error, no state change
    else token valid
        AUTH-->>API: player A
        API->>SVC: resign(playerA)
        SVC->>REPO: BEGIN IMMEDIATE; read game
        alt fewer than two players or game already finished
            REPO-->>SVC: not resignable
            SVC-->>API: conflict 409
            API-->>A: 409 JSON error, state unchanged
        else resignable
            SVC->>REPO: status=finished, winner=player 2; COMMIT
            REPO-->>SVC: committed
            API-->>A: 200 JSON {status: finished, winner: player 2}
        end
    end
```

### 3.6 Component Diagram

```mermaid
flowchart LR
    WEB["<<component>>\nWebPage (index.html + polling JS)"]
    API["<<component>>\nApiHandler"]
    AUTH["<<component>>\nTokenAuthenticator"]
    SVC["<<component>>\nGameService"]
    FLEET["<<component>>\nFleetValidator"]
    BATTLE["<<component>>\nBattleResolver"]
    REPO["<<component>>\nGameRepository"]
    DB["<<component>>\nSqliteAdapter"]
    DBF[("game.db\nSQLite file")]

    WEB -.->|"<<use>> IJsonApi over HTTP"| API
    API -.->|"<<use>> ITokenCheck"| AUTH
    API -.->|"<<use>> IGameActions"| SVC
    SVC -.->|"<<use>> IFleetRules"| FLEET
    SVC -.->|"<<use>> IShotResolution"| BATTLE
    SVC -.->|"<<use>> IGameStore"| REPO
    REPO -.->|"<<use>> ISql"| DB
    DB -->|"sqlite3 file I/O: games, players, ships, shots"| DBF
    WEB -.->|"<<use>> IRandomFleetGenerator (in-browser JS)"| WEB
```

### 3.7 Deployment Diagram

```mermaid
flowchart TB
    subgraph ClientA["<<device>>\nPlayer A Workstation"]
        BA["<<artifact>>\nBrowser + index.html JS"]
    end
    subgraph ClientB["<<device>>\nPlayer B Workstation"]
        BB["<<artifact>>\nBrowser + index.html JS"]
    end
    subgraph ServerNode["<<executionEnvironment>>\nPython 3 stdlib http.server on 127.0.0.1:8000"]
        APP["<<artifact>>\nsea_battle_server.py"]
        PAGE["<<artifact>>\nindex.html (static page)"]
        DBF[("<<artifact>>\ngame.db (SQLite file)")]
    end
    BA -->|"HTTP GET /: HTML page (contains no player tokens)"| APP
    BA -->|"HTTP JSON: player A token + own actions (fleet, fire, state, resign)"| APP
    BB -->|"HTTP GET /: HTML page (contains no player tokens)"| APP
    BB -->|"HTTP JSON: player B token + own actions (fleet, fire, state, resign)"| APP
    APP -->|"HTTP JSON response: own fleet, own shot results, turn, status (never opponent ships or opponent token)"| BA
    APP -->|"HTTP JSON response: own fleet, own shot results, turn, status (never opponent ships or opponent token)"| BB
    APP -->|"read static file: index.html bytes"| PAGE
    APP -->|"sqlite3 file I/O: games, players, ships, shots, tokens"| DBF
```

---

_Design status: approved_
