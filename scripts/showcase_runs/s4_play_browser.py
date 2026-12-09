import random
import re
import sys
import time

sys.path.insert(0, sys.argv[1])
from playwright.sync_api import sync_playwright

OUT = sys.argv[2]
URL = "http://127.0.0.1:8000/"
res = []


def check(n, ok, d=""):
    res.append(ok)
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f"  [{d}]"), flush=True)


def body(p):
    return re.sub(r"\s+", " ", p.inner_text("body"))


def wait_text(p, pattern, timeout=8):
    end = time.time() + timeout
    while time.time() < end:
        if re.search(pattern, body(p)):
            return True
        time.sleep(0.1)
    return False


with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome", headless=True)
    p1 = b.new_context(viewport={"width": 1100, "height": 950}).new_page()
    p2 = b.new_context(viewport={"width": 1100, "height": 950}).new_page()
    errors = []
    for p in (p1, p2):
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(URL)
    p1.click("#createBtn")
    p1.wait_for_timeout(1200)
    code = re.search(
        r"\b([A-Z0-9]{6})\b",
        p1.inner_text("#lobbyMsg") + " " + p1.inner_text("#status"),
    ).group(1)
    p2.fill("#joinCodeInput", code)
    p2.click("#joinBtn")
    for p in (p1, p2):
        p.click("#randomBtn")
        p.wait_for_timeout(200)
        p.click("#submitFleetBtn")
    check(
        "page says 'You are player 1'",
        wait_text(p1, "You are player 1"),
        body(p1)[:200],
    )
    check(
        "page says 'You are player 2'",
        wait_text(p2, "You are player 2"),
        body(p2)[:200],
    )
    wait_text(p1, "your turn")
    # find player 2's ships (test only) and group them into ships by reading cells
    idx = set(
        p2.eval_on_selector_all(
            "#ownGrid .cell",
            "els => els.map((e,i)=>e.classList.contains('ship')?i:-1).filter(i=>i>=0)",
        )
    )
    empty = [i for i in range(100) if i not in idx]
    def turn_wait(p):
        return wait_text(p, "your turn|finished", 10)

    def shoot(p, i):
        p.locator("#enemyGrid .cell").nth(i).click()

    def p2_random_miss():
        turn_wait(p2)
        i = rnd.pop(0)
        shoot(p2, i)
        wait_text(p1, "your turn", 8)

    rnd = [i for i in range(100)]
    random.seed(11)
    random.shuffle(rnd)
    own1 = set(
        p1.eval_on_selector_all(
            "#ownGrid .cell",
            "els => els.map((e,i)=>e.classList.contains('ship')?i:-1).filter(i=>i>=0)",
        )
    )
    rnd = [
        i for i in rnd if i not in own1
    ]  # player 2 only misses, to keep the test short
    # 1) a miss
    shoot(p1, empty[0])
    check("shooter sees 'Miss.'", wait_text(p1, r"Miss\."), p1.inner_text("#shotMsg"))
    p2_random_miss()
    # 2) sink ships one by one, cell by cell (flood-fill neighbours to find each ship)
    remaining = set(idx)
    first_sink = True
    while remaining:
        start = min(remaining)
        ship = {start}
        frontier = [start]
        while frontier:
            c = frontier.pop()
            for n in (c - 1, c + 1, c - 10, c + 10):
                if (
                    n in remaining
                    and n not in ship
                    and (abs(n % 10 - c % 10) + abs(n // 10 - c // 10)) == 1
                ):
                    ship.add(n)
                    frontier.append(n)
        # touching ships can merge in the flood fill; fire cell by cell and read the text after each shot
        for k, c in enumerate(sorted(ship)):
            turn_wait(p1)
            shoot(p1, c)
            remaining.discard(c)
            time.sleep(0.4)
            msg = p1.inner_text("#shotMsg")
            if "sank" in msg and first_sink:
                check(
                    f"shooter sees '{msg.strip()}'",
                    re.search(r"You sank a ship of length \d!", msg) is not None,
                    msg,
                )
                L = int(re.search(r"length (\d)", msg).group(1))
                check(
                    "opponent sees 'Your ship of length N was sunk.'",
                    wait_text(p2, rf"Your ship of length {L} was sunk\."),
                    p2.inner_text("#shotMsg"),
                )
                time.sleep(2.2)
                s1 = p1.locator("#enemyGrid .cell.sunk").count()
                s2 = p2.locator("#ownGrid .cell.sunk").count()
                check(
                    f"all {L} cells of the sunk ship marked on both grids",
                    s1 == L and s2 == L,
                    (s1, s2),
                )
                p1.screenshot(path=f"{OUT}/5_sunk_p1.png", full_page=True)
                p2.screenshot(path=f"{OUT}/5_sunk_p2.png", full_page=True)
                first_sink = False
            elif (
                k == 0
                and first_sink is not False
                and "Hit!" not in msg
                and "sank" not in msg
            ):
                pass
            if len(remaining) == 16:
                check(
                    "shooter sees 'Hit!' on a first hit",
                    "Hit!" in msg or "sank" in msg,
                    msg,
                )
            if not remaining:
                break
            p2_random_miss()
    check("winner sees 'You won!'", wait_text(p1, "You won!"), body(p1)[:250])
    check("loser sees 'You lost.'", wait_text(p2, "You lost\\.", 6), body(p2)[:250])
    time.sleep(2.2)
    check(
        "Resign button hidden after the end (both)",
        not p1.is_visible("#resignBtn") and not p2.is_visible("#resignBtn"),
    )
    check(
        "all 17 enemy cells marked sunk for the winner",
        p1.locator("#enemyGrid .cell.sunk").count() == 17,
        p1.locator("#enemyGrid .cell.sunk").count(),
    )
    p1.screenshot(path=f"{OUT}/6_won_p1.png", full_page=True)
    p2.screenshot(path=f"{OUT}/6_lost_p2.png", full_page=True)
    check("no JavaScript errors", not errors, errors[:2])
    b.close()
print(f"\n{sum(res)}/{len(res)} browser checks passed")
