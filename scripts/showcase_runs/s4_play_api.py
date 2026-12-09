"""Two scripted players play a full Sea Battle game against the deployed server."""

import json
import threading
import random
import subprocess
import sys
import urllib.request
import urllib.error

B = "http://127.0.0.1:8000"
DIST = sys.argv[1]
checks = []


def check(name, ok, detail=""):
    checks.append((name, ok))
    print(
        ("PASS " if ok else "FAIL ")
        + name
        + (f"  [{detail}]" if detail and not ok else "")
    )


def call(method, path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        B + path,
        data=data,
        method=method,
        headers={
            "Content-Type": "application/json",
            **({"X-Player-Token": token} if token else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def ship(length, r, c, o):
    return {"length": length, "start_row": r, "start_col": c, "orientation": o}


FLEET1 = [
    ship(5, 0, 0, "horizontal"),
    ship(4, 2, 9, "vertical"),
    ship(3, 6, 1, "horizontal"),
    ship(3, 7, 5, "vertical"),
    ship(2, 9, 8, "horizontal"),
]
FLEET2 = [
    ship(5, 1, 1, "vertical"),
    ship(4, 8, 3, "horizontal"),
    ship(3, 0, 5, "horizontal"),
    ship(3, 4, 7, "vertical"),
    ship(2, 5, 4, "horizontal"),
]


def cells(fleet):
    return {
        (
            s["start_row"] + (i if s["orientation"] == "vertical" else 0),
            s["start_col"] + (i if s["orientation"] == "horizontal" else 0),
        )
        for s in fleet
        for i in range(s["length"])
    }


# --- lobby -----------------------------------------------------------------
st, g = call("POST", "/api/games", {})
check("create game", st in (200, 201) and len(g.get("join_code", "")) == 6, g)
gid, t1, code = g["game_id"], g["player_token"], g["join_code"]
st, j = call("POST", f"/api/games/{code}/join", {})
check(
    "player 2 joins with the code",
    st == 200 and j.get("player_token") not in (None, t1),
    j,
)
t2 = j["player_token"]
st, _ = call("POST", f"/api/games/{code}/join", {})
check("third player cannot join (409)", st == 409, st)
st, _ = call("GET", f"/api/games/{gid}/state")
check("state without token -> 401", st == 401, st)
st, _ = call("GET", f"/api/games/{gid}/state", token="wrong")
check("state with wrong token -> 401", st == 401, st)

# --- fleets ------------------------------------------------------------------
bad = FLEET1[:4] + [ship(2, 0, 1, "horizontal")]
st, _ = call("POST", f"/api/games/{gid}/fleet", {"ships": bad}, t1)
check("overlapping fleet rejected (400)", st == 400, st)
st, _ = call(
    "POST",
    f"/api/games/{gid}/fleet",
    {"ships": FLEET1[:4] + [ship(2, 9, 9, "horizontal")]},
    t1,
)
check("ship off the grid rejected (400)", st == 400, st)
st, _ = call("POST", f"/api/games/{gid}/fire", {"row": 0, "col": 0}, t1)
check("fire before fleets -> 409", st == 409, st)
st, r = call("POST", f"/api/games/{gid}/fleet", {"ships": FLEET1}, t1)
check("player 1 places fleet", st == 200, r)
st, _ = call("POST", f"/api/games/{gid}/fleet", {"ships": FLEET1}, t1)
check("placing twice -> 409", st == 409, st)
st, r = call("POST", f"/api/games/{gid}/fleet", {"ships": FLEET2}, t2)
check(
    "player 2 places fleet, game active", st == 200 and r.get("status") == "active", r
)

# --- privacy -----------------------------------------------------------------
_, s2 = call("GET", f"/api/games/{gid}/state", token=t2)
text = json.dumps(s2)
check(
    "player 2 sees only own fleet",
    {
        (c["row"], c["col"]) if isinstance(c, dict) else tuple(c)
        for sh in s2["your_fleet"]
        for c in sh.get("cells", [])
    }
    <= cells(FLEET2)
    and len(s2["your_fleet"]) == 5,
    s2["your_fleet"][:1],
)
check("player 1's token never in player 2's view", t1 not in text)
check("player 2 moves second", s2["your_turn"] is False and s2["current_turn"] == 1, s2)
st, _ = call("POST", f"/api/games/{gid}/fire", {"row": 0, "col": 0}, t2)
check("out of turn -> 409", st == 409, st)

# --- the game ------------------------------------------------------------------
p1_targets = [(r, c) for r in range(10) for c in range(10)]  # systematic sweep
p2_targets = [(r, c) for r in range(10) for c in range(10)]
random.seed(7)
random.shuffle(p2_targets)
enemy_of = {1: cells(FLEET2), 2: cells(FLEET1)}
hits = {1: set(), 2: set()}
shots = {1: 0, 2: 0}
sunk_lengths = {1: [], 2: []}
turn, restarted, wrong = 1, False, []
while True:
    tok = t1 if turn == 1 else t2
    r, c = (p1_targets if turn == 1 else p2_targets).pop(0)
    st, res = call("POST", f"/api/games/{gid}/fire", {"row": r, "col": c}, tok)
    if st != 200:
        wrong.append(("fire", turn, r, c, st, res))
        break
    shots[turn] += 1
    expected_hit = (r, c) in enemy_of[turn]
    got = res.get("result")
    if expected_hit:
        hits[turn].add((r, c))
    if (got == "miss") == expected_hit:
        wrong.append(("result", turn, r, c, got))
    if got == "sunk":
        sunk_lengths[turn].append(
            res.get("ship_length") or res.get("sunk_length") or res.get("length")
        )
    if shots[1] == 1 and turn == 1:
        st, _ = call("POST", f"/api/games/{gid}/fire", {"row": r, "col": c}, t1)
        check("player 1 fires again right away -> 409 (turn passed)", st == 409, st)
    if shots[2] == 1 and turn == 2:
        # duplicate shot later by player 1 at its first target, when it is its turn
        pass
    if len(hits[turn]) == 17:
        check(
            f"player {turn} wins after sinking all 17 cells",
            res.get("status") == "finished"
            or res.get("winner") == turn
            or res.get("game_over"),
            res,
        )
        winner = turn
        break
    if not restarted and shots[1] == 30:
        print("... restarting the server mid-game (docker compose restart)")
        subprocess.run(
            ["docker", "compose", "-p", "sea", "restart"], cwd=DIST, capture_output=True
        )
        subprocess.run(
            ["docker", "compose", "-p", "sea", "up", "-d", "--wait"],
            cwd=DIST,
            capture_output=True,
        )
        _, s1 = call("GET", f"/api/games/{gid}/state", token=t1)
        check(
            "game survives a server restart (shots, turn kept)",
            len(s1["your_shots"]) == 30
            and s1["status"] == "active"
            and s1["current_turn"] == 2,
            (len(s1.get("your_shots", [])), s1.get("current_turn")),
        )
        restarted = True
    if shots[1] == 5 and turn == 2:
        pass
    turn = 2 if turn == 1 else 1
    if turn == 1 and shots[1] == 10:
        st, _ = call("POST", f"/api/games/{gid}/fire", {"row": 0, "col": 0}, t1)
        check("duplicate shot at the same cell -> 409", st == 409, st)

check("every shot answered correctly (hit/miss/sunk)", not wrong, wrong[:3])
check(
    "sunk reported with the ship's length",
    sorted(x for x in sunk_lengths[winner] if x) == [2, 3, 3, 4, 5],
    sunk_lengths[winner],
)
_, s1 = call("GET", f"/api/games/{gid}/state", token=t1)
_, s2 = call("GET", f"/api/games/{gid}/state", token=t2)
check(
    "both players see the game finished with the same winner",
    s1["status"] == s2["status"] == "finished"
    and s1["winner"] == s2["winner"] == winner,
    (s1["status"], s1["winner"], s2["winner"]),
)
loser_tok = t2 if winner == 1 else t1
st, _ = call("POST", f"/api/games/{gid}/fire", {"row": 9, "col": 9}, loser_tok)
check("no shots after the game ended (409)", st == 409, st)
st, _ = call("POST", f"/api/games/{gid}/resign", {}, loser_tok)
check("no resign after the game ended (409)", st == 409, st)
print(f"\nwinner: player {winner}; shots: P1={shots[1]}, P2={shots[2]}")

# --- second game: resign -------------------------------------------------------
_, g = call("POST", "/api/games", {})
_, j = call("POST", f"/api/games/{g['join_code']}/join", {})
call("POST", f"/api/games/{g['game_id']}/fleet", {"ships": FLEET1}, g["player_token"])
call("POST", f"/api/games/{g['game_id']}/fleet", {"ships": FLEET2}, j["player_token"])
st, r = call("POST", f"/api/games/{g['game_id']}/resign", {}, g["player_token"])
_, s = call("GET", f"/api/games/{g['game_id']}/state", token=j["player_token"])
check(
    "resign: the other player wins",
    st == 200 and s["status"] == "finished" and s["winner"] == 2,
    (st, s.get("winner")),
)

# --- concurrency: both players shoot at once -----------------------------------

_, g = call("POST", "/api/games", {})
_, j = call("POST", f"/api/games/{g['join_code']}/join", {})
gid3 = g["game_id"]
call("POST", f"/api/games/{gid3}/fleet", {"ships": FLEET1}, g["player_token"])
call("POST", f"/api/games/{gid3}/fleet", {"ships": FLEET2}, j["player_token"])
out = []
ths = [
    threading.Thread(
        target=lambda c=c: out.append(
            call(
                "POST",
                f"/api/games/{gid3}/fire",
                {"row": 4, "col": c},
                g["player_token"],
            )[0]
        )
    )
    for c in range(5)
]
[t.start() for t in ths]
[t.join() for t in ths]
check(
    "5 simultaneous shots by player 1: exactly one accepted",
    sorted(out) == [200, 409, 409, 409, 409],
    sorted(out),
)

logs = subprocess.run(
    ["docker", "compose", "-p", "sea", "logs"], cwd=DIST, capture_output=True, text=True
).stdout
check("no player token appears in the server log", t1 not in logs and t2 not in logs)
print(f"\n{sum(ok for _, ok in checks)}/{len(checks)} checks passed")
