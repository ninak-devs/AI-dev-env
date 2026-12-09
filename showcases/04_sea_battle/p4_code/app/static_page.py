"""Embedded single-page HTML client for the Sea Battle server.

The page is kept as a Python string constant so that the application ships
without any static asset directory (only ``.py`` files are deployed).
"""
from __future__ import annotations

INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Sea Battle</title>
<style>
  body { font-family: system-ui, sans-serif; margin: 1rem; background: #0b1c2c; color: #e8f1f8; }
  h1 { font-size: 1.4rem; margin: 0 0 .5rem 0; }
  h2 { font-size: 1rem; margin: .2rem 0 .4rem 0; }
  button { padding: .4rem .8rem; margin: .2rem .2rem .2rem 0; cursor: pointer; border-radius: 4px; border: 1px solid #2a4a66; background: #17405f; color: #e8f1f8; }
  button:hover { background: #1f557d; }
  input, select { padding: .25rem; margin: .1rem .3rem .1rem 0; width: 4rem; background: #0f2b42; color: #e8f1f8; border: 1px solid #2a4a66; border-radius: 4px; }
  .grid { display: grid; grid-template-columns: repeat(10, 28px); grid-template-rows: repeat(10, 28px); gap: 2px; margin: .5rem 0; }
  .cell { width: 28px; height: 28px; background: #123a5a; border-radius: 3px; }
  .cell.ship { background: #4c9be8; }
  .cell.hit { background: #e05a4c; }
  .cell.miss { background: #6b7c8c; }
  .cell.sunk { background: #8b1f14; }
  .cell.clickable:hover { outline: 2px solid #ffd166; }
  .row { display: flex; align-items: center; gap: .3rem; flex-wrap: wrap; }
  .panel { border: 1px solid #2a4a66; padding: .6rem; margin: .6rem 0; border-radius: 6px; }
  .muted { color: #9fb6c9; font-size: .85rem; }
  .code { font-family: monospace; font-size: 1.1rem; letter-spacing: .15rem; color: #ffd166; }
</style>
</head>
<body>
<h1>Sea Battle</h1>
<div id="status" class="muted">Not connected.</div>

<div id="lobby" class="panel">
  <button id="createBtn">Create game</button>
  <input id="joinCodeInput" maxlength="6" placeholder="CODE" style="width:6rem" />
  <button id="joinBtn">Join game</button>
  <div id="lobbyMsg" class="muted"></div>
</div>

<div id="fleetPanel" class="panel" hidden>
  <h2>Place your fleet</h2>
  <button id="randomBtn">Random fleet</button>
  <div id="manualRows"></div>
  <button id="submitFleetBtn">Submit fleet</button>
  <div id="fleetMsg" class="muted"></div>
</div>

<div id="gamePanel" hidden>
  <div class="panel">
    <h2>Your grid</h2>
    <div id="ownGrid" class="grid"></div>
  </div>
  <div class="panel">
    <h2>Enemy grid</h2>
    <div id="enemyGrid" class="grid"></div>
    <div id="shotMsg" class="muted"></div>
    <button id="resignBtn">Resign</button>
  </div>
</div>

<script>
(function () {
  "use strict";

  var LENGTHS = [5, 4, 3, 3, 2];
  var app = { gameId: null, token: null, playerNumber: null, candidateFleet: null, timer: null, last: null };

  function el(id) { return document.getElementById(id); }

  function api(path, options) {
    options = options || {};
    var headers = { "Content-Type": "application/json" };
    if (app.token) { headers["X-Player-Token"] = app.token; }
    return fetch(path, {
      method: options.method || "GET",
      headers: headers,
      body: options.body
    }).then(function (res) {
      return res.json().catch(function () {
        return { error: "bad_response", message: "invalid JSON from server" };
      }).then(function (body) {
        if (!res.ok) { throw new Error(body.message || body.error || ("HTTP " + res.status)); }
        return body;
      });
    });
  }

  // ---- grids ---------------------------------------------------------
  function buildGrid(container, onClick) {
    container.innerHTML = "";
    for (var r = 0; r < 10; r++) {
      for (var c = 0; c < 10; c++) {
        var d = document.createElement("div");
        d.className = "cell";
        d.dataset.row = String(r);
        d.dataset.col = String(c);
        if (onClick) {
          d.classList.add("clickable");
          (function (row, col) {
            d.addEventListener("click", function () { onClick(row, col); });
          })(r, c);
        }
        container.appendChild(d);
      }
    }
  }

  function shipCells(ship) {
    var cells = [];
    for (var i = 0; i < ship.length; i++) {
      var r = ship.orientation === "horizontal" ? ship.start_row : ship.start_row + i;
      var c = ship.orientation === "horizontal" ? ship.start_col + i : ship.start_col;
      if (r > 9 || c > 9) { return null; }
      cells.push(r + "," + c);
    }
    return cells;
  }

  function validateFleet(ships) {
    var occupied = {};
    for (var i = 0; i < ships.length; i++) {
      var cells = shipCells(ships[i]);
      if (!cells) { return "Ship of length " + ships[i].length + " does not fit on the grid"; }
      for (var j = 0; j < cells.length; j++) {
        if (occupied[cells[j]]) { return "Ships overlap at " + cells[j]; }
        occupied[cells[j]] = true;
      }
    }
    return null;
  }

  // ---- manual entry ---------------------------------------------------
  function buildManualRows() {
    var wrap = el("manualRows");
    wrap.innerHTML = "";
    for (var i = 0; i < LENGTHS.length; i++) {
      var div = document.createElement("div");
      div.className = "row";
      div.innerHTML =
        '<span>Ship ' + (i + 1) + ' (length ' + LENGTHS[i] + ')</span>' +
        '<input type="number" min="0" max="9" value="0" id="r' + i + '" title="start row" />' +
        '<input type="number" min="0" max="9" value="0" id="c' + i + '" title="start column" />' +
        '<select id="o' + i + '">' +
        '<option value="horizontal">horizontal</option>' +
        '<option value="vertical">vertical</option>' +
        '</select>';
      wrap.appendChild(div);
    }
  }

  function readManualFleet() {
    var ships = [];
    for (var i = 0; i < LENGTHS.length; i++) {
      var r = parseInt(el("r" + i).value, 10);
      var c = parseInt(el("c" + i).value, 10);
      var o = el("o" + i).value;
      if (isNaN(r) || isNaN(c) || r < 0 || r > 9 || c < 0 || c > 9) {
        return { error: "Ship " + (i + 1) + ": start cell must be 0..9" };
      }
      ships.push({ length: LENGTHS[i], start_row: r, start_col: c, orientation: o });
    }
    var problem = validateFleet(ships);
    if (problem) { return { error: problem }; }
    return { ships: ships };
  }

  // ---- random fleet ---------------------------------------------------
  function randomFleet() {
    for (var attempt = 0; attempt < 500; attempt++) {
      var occupied = {};
      var ships = [];
      var ok = true;
      for (var s = 0; s < LENGTHS.length; s++) {
        var len = LENGTHS[s];
        var placed = false;
        for (var t = 0; t < 300; t++) {
          var horiz = Math.random() < 0.5;
          var r = Math.floor(Math.random() * 10);
          var c = Math.floor(Math.random() * 10);
          var cells = [];
          var fits = true;
          for (var i = 0; i < len; i++) {
            var rr = horiz ? r : r + i;
            var cc = horiz ? c + i : c;
            if (rr > 9 || cc > 9) { fits = false; break; }
            cells.push(rr + "," + cc);
          }
          if (!fits) { continue; }
          var clash = false;
          for (var k = 0; k < cells.length; k++) {
            if (occupied[cells[k]]) { clash = true; break; }
          }
          if (clash) { continue; }
          for (var m = 0; m < cells.length; m++) { occupied[cells[m]] = true; }
          ships.push({ length: len, start_row: r, start_col: c, orientation: horiz ? "horizontal" : "vertical" });
          placed = true;
          break;
        }
        if (!placed) { ok = false; break; }
      }
      if (ok) { return ships; }
    }
    return null;
  }

  // ---- rendering ------------------------------------------------------
  function renderOwnGrid() {
    var cells = el("ownGrid").children;
    var i;
    for (i = 0; i < cells.length; i++) { cells[i].className = "cell"; }

    var data = app.last;
    var hasServerFleet = data && data.your_fleet && data.your_fleet.length > 0;

    if (hasServerFleet) {
      for (i = 0; i < data.your_fleet.length; i++) {
        var ship = data.your_fleet[i];
        for (var j = 0; j < ship.cells.length; j++) {
          var cell = cells[ship.cells[j][0] * 10 + ship.cells[j][1]];
          if (cell) {
            cell.classList.add("ship");
            if (ship.status === "sunk") { cell.classList.add("sunk"); }
          }
        }
      }
    } else if (app.candidateFleet) {
      for (i = 0; i < app.candidateFleet.length; i++) {
        var cs = shipCells(app.candidateFleet[i]) || [];
        for (var k = 0; k < cs.length; k++) {
          var parts = cs[k].split(",");
          var target = cells[parseInt(parts[0], 10) * 10 + parseInt(parts[1], 10)];
          if (target) { target.classList.add("ship"); }
        }
      }
    }

    if (data && data.opponent_shots) {
      for (i = 0; i < data.opponent_shots.length; i++) {
        var shot = data.opponent_shots[i];
        var d = cells[shot.row * 10 + shot.col];
        if (!d) { continue; }
        if (shot.result === "sunk") { d.classList.add("sunk"); }
        else if (shot.result === "miss") { d.classList.add("miss"); }
        else { d.classList.add("hit"); }
      }
    }
  }

  function renderEnemyGrid() {
    var cells = el("enemyGrid").children;
    var i;
    for (i = 0; i < cells.length; i++) { cells[i].className = "cell clickable"; }
    var data = app.last;
    if (data && data.your_shots) {
      for (i = 0; i < data.your_shots.length; i++) {
        var shot = data.your_shots[i];
        var d = cells[shot.row * 10 + shot.col];
        if (!d) { continue; }
        if (shot.result === "miss") { d.classList.add("miss"); }
        else if (shot.result === "sunk") { d.classList.add("sunk"); }
        else { d.classList.add("hit"); }
      }
    }
    if (data && data.sunk_enemy_cells) {
      for (i = 0; i < data.sunk_enemy_cells.length; i++) {
        var sc = data.sunk_enemy_cells[i];
        var sd = cells[sc[0] * 10 + sc[1]];
        if (sd) { sd.classList.add("sunk"); }
      }
    }
  }

  function describeShot(result) {
    if (result.result === "sunk") {
      return "You sank a ship of length " + result.ship_length + "!";
    }
    if (result.result === "hit") { return "Hit!"; }
    return "Miss.";
  }

  function render() {
    var data = app.last;
    if (!data) { return; }
    var text = "You are player " + data.your_player_number +
      " \u2014 Game " + data.game_id + " \u2014 status: " + data.status;
    if (data.status === "finished") {
      text += (data.winner === data.your_player_number) ? " \u2014 You won!" : " \u2014 You lost.";
    } else if (data.status === "active") {
      text += data.your_turn ? " \u2014 your turn" : " \u2014 opponent's turn";
    } else if (data.status === "waiting_for_opponent") {
      text += " \u2014 share join code " + data.join_code;
    }
    el("status").textContent = text;

    el("resignBtn").hidden = (data.status === "finished");

    var incoming = "";
    if (data.opponent_shots) {
      for (var s = 0; s < data.opponent_shots.length; s++) {
        var os = data.opponent_shots[s];
        if (os.result === "sunk" && os.ship_length) {
          incoming = "Your ship of length " + os.ship_length + " was sunk.";
        }
      }
    }
    if (incoming) { el("shotMsg").textContent = incoming; }

    var hasFleet = data.your_fleet && data.your_fleet.length > 0;
    el("fleetPanel").hidden = hasFleet || data.status === "finished";
    el("gamePanel").hidden = false;
    renderOwnGrid();
    renderEnemyGrid();
  }

  // ---- polling --------------------------------------------------------
  function refresh() {
    if (!app.gameId || !app.token) { return; }
    api("/api/games/" + app.gameId + "/state").then(function (data) {
      app.last = data;
      render();
    }).catch(function (err) {
      el("status").textContent = "Error: " + err.message;
    });
  }

  function startPolling() {
    if (app.timer) { clearInterval(app.timer); }
    app.timer = setInterval(refresh, 2000);
    refresh();
  }

  // ---- actions --------------------------------------------------------
  function enterGame(gameId, token, playerNumber) {
    app.gameId = gameId;
    app.token = token;
    app.playerNumber = playerNumber;
    el("lobby").hidden = true;
    el("fleetPanel").hidden = false;
    el("gamePanel").hidden = false;
    startPolling();
  }

  function fireAt(row, col) {
    if (!app.last || app.last.status !== "active" || !app.last.your_turn) { return; }
    api("/api/games/" + app.gameId + "/fire", {
      method: "POST",
      body: JSON.stringify({ row: row, col: col })
    }).then(function (result) {
      el("shotMsg").textContent = describeShot(result);
      refresh();
    }).catch(function (err) {
      el("status").textContent = "Shot rejected: " + err.message;
    });
  }

  // ---- wiring ---------------------------------------------------------
  buildGrid(el("ownGrid"), null);
  buildGrid(el("enemyGrid"), fireAt);
  buildManualRows();

  el("createBtn").addEventListener("click", function () {
    api("/api/games", { method: "POST", body: "{}" }).then(function (res) {
      el("lobbyMsg").innerHTML = 'Join code: <span class="code">' + res.join_code + '</span>';
      enterGame(res.game_id, res.player_token, res.player_number);
    }).catch(function (err) {
      el("lobbyMsg").textContent = "Error: " + err.message;
    });
  });

  el("joinBtn").addEventListener("click", function () {
    var code = (el("joinCodeInput").value || "").trim().toUpperCase();
    if (!code) { el("lobbyMsg").textContent = "Enter a join code."; return; }
    api("/api/games/" + encodeURIComponent(code) + "/join", { method: "POST", body: "{}" })
      .then(function (res) {
        enterGame(res.game_id, res.player_token, res.player_number);
      }).catch(function (err) {
        el("lobbyMsg").textContent = "Error: " + err.message;
      });
  });

  el("randomBtn").addEventListener("click", function () {
    var fleet = randomFleet();
    if (!fleet) { el("fleetMsg").textContent = "Could not generate a fleet, try again."; return; }
    app.candidateFleet = fleet;
    el("fleetMsg").textContent = "Random fleet generated \u2014 review it on your grid, then submit.";
    renderOwnGrid();
  });

  el("submitFleetBtn").addEventListener("click", function () {
    var manual = readManualFleet();
    var fleet = app.candidateFleet;
    if (manual.ships) {
      // Prefer the manual entry when it is complete and valid.
      fleet = manual.ships;
    } else if (!fleet) {
      el("fleetMsg").textContent = manual.error || "Place a fleet first.";
      return;
    }
    api("/api/games/" + app.gameId + "/fleet", {
      method: "POST",
      body: JSON.stringify({ ships: fleet })
    }).then(function () {
      app.candidateFleet = null;
      el("fleetMsg").textContent = "Fleet submitted.";
      refresh();
    }).catch(function (err) {
      el("fleetMsg").textContent = "Fleet rejected: " + err.message;
    });
  });

  el("resignBtn").addEventListener("click", function () {
    if (!app.gameId) { return; }
    api("/api/games/" + app.gameId + "/resign", { method: "POST", body: "{}" })
      .then(function () { refresh(); })
      .catch(function (err) { el("status").textContent = "Resign rejected: " + err.message; });
  });
})();
</script>
</body>
</html>
"""
