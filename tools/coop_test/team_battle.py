"""The checks for a custom battle of two to four players in teams, used by the tests test_teams_*.

A split is one letter per seat, the host first: "XXA" = the host and seat 1 play X-COM, seat 2 plays the aliens. "AAA" =
every player on the aliens, X-COM is run by the computer.

Every check asks every machine, and the checks about a message look at the other side's machines and want nothing there.
"""

import time

import party
import session
from session import battle_state, event_state

MISSION = "STR_MEDIUM_SCOUT"        # map seed 1: seven soldiers against five sectoids of two ranks
CREW = 7
SIDE = {"X": "xcom", "A": "alien"}
ABANDON = "abandon_mission"


class Failed(Exception):
    pass


def want(ok, what):
    if not ok:
        raise Failed(what)


def seats_of(split, letter):
    return [n for n, c in enumerate(split) if c == letter]


def start(p, split, mission=MISSION, race=None):
    """The battle of `split` from the lobby to turn 1 on every machine."""
    teams = {n: "Alien" for n in seats_of(split, "A")}
    xcom = seats_of(split, "X")
    crew = {n: list(range(CREW))[place::len(xcom)] for place, n in enumerate(xcom) if n}     # in turn, the host keeps the rest
    before = (lambda p: p.host.ok({"cmd": "newbattle_race", "race": race})) if race else None
    p.start_battle(mission=mission, teams=teams, seats=crew, seed=1, before_ok=before)


def units(gc):
    return {u["id"]: u for u in battle_state(gc).get("units") or []}


def alive(gc, seat):
    return sorted(i for i, u in units(gc).items() if u["coop"] == seat and not u["isOut"])


def check_sides(p, split):
    """Every machine names the same side for every seat, and its own."""
    names = [SIDE[c] for c in split]
    for n in range(len(split)):
        said = p.seat(n).ok({"cmd": "coop_sides"})
        want(said["sides"][:len(split)] == names, f"seat {n} knows the sides {said['sides']}, want {names}")
        want(said["mySide"] == names[n], f"seat {n} says it plays {said['mySide']}, want {names[n]}")


def check_units(p, split):
    """Every player has units of its own side only. The aliens are dealt in turn like cards, rank by rank: neither the
    whole nor one rank differs by more than one between two players. Every machine names the same player for every unit."""
    owners = [{i: u["coop"] for i, u in units(gc).items()} for gc in p.all]
    want(all(o == owners[0] for o in owners), f"the machines name different players for the units: {owners}")
    human_xcom = "X" in split
    for letter, faction in (("X", 0), ("A", 1 if human_xcom else 0)):
        seats = seats_of(split, letter)
        if not seats:
            continue
        side = [u for u in units(p.host).values() if u["faction"] == faction]
        strangers = sorted(u["id"] for u in side if u["coop"] not in seats)
        want(not strangers, f"units {strangers} of side {SIDE[letter]} belong to nobody on it")
        shares = [sum(u["coop"] == s for u in side) for s in seats]
        want(min(shares) > 0 and max(shares) - min(shares) <= 1, f"side {SIDE[letter]}: shares {shares} of seats {seats}")
        if letter == "A" and split != "AA":      # two players on the aliens have one half each, whatever the ranks
            for rank in sorted({u["type"] for u in side}):
                part = [sum(u["coop"] == s and u["type"] == rank for u in side) for s in seats]
                want(max(part) - min(part) <= 1, f"{rank}: {part} for the seats {seats}")


def check_sight(p, split):
    """Allies see the same enemies, and their own side whole. Two sides that see different things prove that it is not
    simply everything."""
    if "X" not in split or "A" not in split:
        return
    seen = {n: {i for i, u in units(p.seat(n)).items() if u["visibleHere"]} for n in range(len(split))}
    for letter, faction in (("X", 0), ("A", 1)):
        seats = seats_of(split, letter)
        own = {i for i, u in units(p.host).items() if u["faction"] == faction}
        for s in seats:
            want(own <= seen[s], f"seat {s} does not see its own side's units {sorted(own - seen[s])}")
            want(seen[s] == seen[seats[0]], f"seats {seats[0]} and {s} are allies and see {sorted(seen[seats[0]] ^ seen[s])} "
                                            f"differently")
    x, a = seats_of(split, "X")[0], seats_of(split, "A")[0]
    want(seen[x] != seen[a], "both sides see exactly the same units")


def end_turn(gc):
    return gc.cmd({"cmd": "battle_action", "action": "end_turn_button"})


def side_turn(gc):
    b = battle_state(gc)
    return b.get("side"), b.get("turn")


def check_turns(p, split):
    """One whole round: a side ends when every one of its players has pressed END TURN, and a press of the other side
    does nothing."""
    def pass_side(seats, others, then):
        for s in others:
            end_turn(p.seat(s))
        for s in seats[:-1]:
            end_turn(p.seat(s))
            time.sleep(1)
            now = [side_turn(gc) for gc in p.all]
            want(all(t != then for t in now), f"the side ended without seat {seats[-1]}: {now}")
        end_turn(p.seat(seats[-1]))
        p.wait_all(f"side and turn {then}", lambda gc: (close_turn_window(gc), side_turn(gc) == then)[1], timeout=60)
        p.wait_battle_idle()

    if "X" in split and "A" in split:
        pass_side(seats_of(split, "X"), seats_of(split, "A"), (1, 1))
        pass_side(seats_of(split, "A"), seats_of(split, "X"), (0, 2))
    else:
        # the computer's X-COM moves first, by itself. The players' own turn is the second
        p.wait_all("the players' turn", lambda gc: (close_turn_window(gc), side_turn(gc) == (0, 2))[1], timeout=90)
        p.wait_battle_idle()
        pass_side(list(range(len(split))), [], (0, 3))


def close_turn_window(gc):
    """Closes the window between two turns, and the box that tells this player about a stunned or panicking unit."""
    top = session.top_state(gc)
    if top == "NextTurnState":
        gc.cmd({"cmd": "close_nextturn"})
    elif top == "InfoboxOKState":
        gc.cmd({"cmd": "click_widget", "match": "ok"})


def check_message_stays(p, split, sender, send, read, what):
    """`send(gc)` on the sender's machine. `read(gc)` is true on every ally's machine and stays false on every enemy's."""
    allies = [n for n in seats_of(split, split[sender]) if n != sender]
    enemies = [n for n, c in enumerate(split) if c != split[sender]]
    want(not any(read(p.seat(n)) for n in allies + enemies), f"{what}: it is there before it was sent")
    send(p.seat(sender))
    if allies:
        p.wait_all(f"{what} at the allies of seat {sender}", read, seats=allies, timeout=10)
    time.sleep(1.5)
    leaked = [n for n in enemies if read(p.seat(n))]
    want(not leaked, f"{what} of seat {sender} reached the enemies {leaked}")


def check_marks(p, split):
    """A motion scanner's mark goes to the scanning player's side only."""
    turn = battle_state(p.host)["turn"]
    for letter, foe in (("X", 1), ("A", 0)):
        for sender in seats_of(split, letter)[-1:]:
            unit = next(i for i, u in units(p.host).items() if u["faction"] == foe and not u["isOut"])
            check_message_stays(p, split, sender, lambda gc: gc.ok({"cmd": "battle_scan_mark", "unit": unit}),
                                lambda gc: units(gc)[unit]["scannedTurn"] == turn, "a scanner mark")


def check_chat(p, split):
    """Chat goes to the own side, with the switch to everybody. A player without an ally writes to everybody."""
    def said(text):
        return lambda gc: any(text in m["text"] for m in gc.ok({"cmd": "chat_log"})["messages"])

    for sender in (seats_of(split, "X")[-1], seats_of(split, "A")[-1]):
        text = f"only for us, says {sender}"
        if split.count(split[sender]) == 1:
            r = p.seat(sender).ok({"cmd": "chat_say", "text": text, "to": "side"})
            want(not r["sides"] and not r["toSide"], f"seat {sender} has no ally and the chat offers a switch: {r}")
            p.wait_all(f"the line of seat {sender}, who has no ally", said(text), timeout=10)
            continue
        check_message_stays(p, split, sender, lambda gc: gc.ok({"cmd": "chat_say", "text": text}), said(text), "a line of chat")
    text = "for everybody"
    p.seat(seats_of(split, "A")[-1]).ok({"cmd": "chat_say", "text": text, "to": "all"})
    p.wait_all("the line for everybody", said(text), timeout=10)


def ask_gift(p, giver, unit, target):
    """The order itself, past the giver's own window. The host's machine has no order to send to itself."""
    if giver:
        p.seat(giver).cmd({"cmd": "battle_intent", "kind": "gift", "actor": unit, "target": target})
    else:
        p.host.cmd({"cmd": "battle_gift", "unit_id": unit, "owner": target})


def check_gifts(p, split):
    """An ally gets the unit, an enemy is not even in the list, and the host refuses it when a machine asks anyway."""
    for letter in "XA":
        seats = seats_of(split, letter)
        giver, gc = seats[-1], p.seat(seats[-1])
        unit = alive(gc, giver)[0]
        allies = [s for s in seats if s != giver]
        if allies:
            gc.ok({"cmd": "battle_gift_select", "unit_id": unit})
            targets = gc.ok({"cmd": "open_battle_gift_dialog"})["targets"]
            gc.ok({"cmd": "dismiss_popup"})
            want(sorted(targets) == allies, f"seat {giver} may give to {targets}, want {allies}")
        else:
            r = gc.cmd({"cmd": "battle_gift_select", "unit_id": unit})
            want(not r.get("ok"), f"seat {giver} has no ally and can pick a unit to give away: {r}")
        for enemy in (n for n, c in enumerate(split) if c != letter):
            ask_gift(p, giver, unit, enemy)
        time.sleep(1)
        want(units(p.host)[unit]["coop"] == giver, f"unit {unit} of seat {giver} went to seat {units(p.host)[unit]['coop']}")
        if allies:
            gc.ok({"cmd": "battle_gift", "unit_id": unit, "owner": allies[0]})
            p.wait_all("the gift", lambda g: units(g)[unit]["coop"] == allies[0], timeout=10)
            r = p.seat(allies[0])
            r.wait_for("the notice of the gift", lambda: session.top_state(r) == "GiftNoticeState" or None, timeout=10)
            r.ok({"cmd": "dismiss_popup"})


def check_giving_up(p, split, asker):
    """ABORT of `asker` on its side's turn: only its side votes, and everybody of it who has a living unit says YES. X-COM
    leaves, or the aliens surrender, and each player gets the result of its own side."""
    letter = split[asker]
    side = seats_of(split, letter)
    voters = [n for n in side if alive(p.host, n)]      # the computer's turn may have killed all units of a player
    enemies = [n for n in range(len(split)) if n not in side]
    gc = p.seat(asker)
    gc.ok({"cmd": "battle_action", "action": "abort"})
    gc.wait_for("the ABORT window", lambda: session.top_state(gc) == "AbortMissionState" or None, timeout=20)
    gc.ok({"cmd": "dismiss_popup"})
    others = [n for n in voters if n != asker]
    for n in others:            # the vote stays open until all of them have answered
        v = p.seat(n)
        v.wait_for("the vote", lambda: v.cmd({"cmd": "vote_state"}).get("active") or None, timeout=20)
    for n in others:
        for e in enemies:       # the host's machine counts every vote, so there it is the window that must not be
            seen = p.seat(e).cmd({"cmd": "vote_state"})
            want(not seen.get("menuOpen") and (e == 0 or not seen.get("active")), f"seat {e}, an enemy, sees the vote: {seen}")
        vote = p.seat(n).cmd({"cmd": "vote_state"})
        want(vote["requiredYes"] == len(voters), f"{vote['requiredYes']} YES are enough, seats {voters} have living units")
        p.seat(n).ok({"cmd": "vote_cast", "id": vote["id"], "yes": True})
    p.wait_all("the end", lambda g: (event_state(g).get("battleEnd") or {}).get("seq") or None, timeout=60)
    end = event_state(p.host)["battleEnd"]
    got = {v["seat"]: v["verdict"] for v in end["perSeatVerdict"]}
    if "X" not in split:
        expect = {n: "abort" for n in side}
    elif letter == "X":
        expect = {**{n: "abort" for n in side}, **{n: "win" for n in enemies}}
    else:
        expect = {**{n: "lose" for n in side}, **{n: "win" for n in enemies}}
        want(end["reason"] == "surrender" and end["aborted"] is False, f"the end: {end}")
    want(got == expect, f"results {got}, want {expect}")


def check_page(p, split, asker):
    """The page after the battle is the same on every machine, with the result of X-COM. Then everybody leaves it."""
    told = {}

    def page(gc):
        if session.top_state(gc) == "CoopState":
            told[gc.name] = gc.cmd({"cmd": "coop_dialog_info"}).get("code")
            gc.cmd({"cmd": "coop_dialog_back"})
        return session.top_state(gc) == "DebriefingState"
    p.wait_all("the page after the battle", page, timeout=30)
    message = session.COOP_DLG_XCOM_RETREATED if split[asker] == "X" else session.COOP_DLG_ALIENS_SURRENDERED
    expect = {p.seat(n).name: message for n in range(len(split)) if split[n] != split[asker]}
    want(told == expect, f"messages about the other side: {told}, want {expect}")
    shown = {n: p.seat(n).ok({"cmd": "debrief_state"}) for n in range(len(split))}
    title = "Craft is lost" if "X" not in split else "UFO is recovered" if split[asker] == "A" else "UFO is not recovered"
    want(shown[0]["title"] == title, f"the page says {shown[0]['title']!r}, want {title!r}")
    for n in range(1, len(split)):
        wrong = {k: (shown[n].get(k), shown[0].get(k)) for k in ("title", "rows", "total", "rating")
                 if shown[n].get(k) != shown[0].get(k)}
        want(not wrong, f"seat {n} reads another page than the host: {wrong}")
    for n in reversed(range(len(split))):
        gc = p.seat(n)
        gc.ok({"cmd": "dismiss_popup"})
        gc.wait_for("the main menu", lambda: session.top_state(gc) == "MainMenuState" or None, timeout=20)


def aliens_turn(p, split):
    """X-COM ends its turn, and the alien players are next."""
    for s in seats_of(split, "X"):
        end_turn(p.seat(s))
    p.wait_all("the aliens' turn", lambda gc: (close_turn_window(gc), side_turn(gc)[0] == 1)[1], timeout=60)


CHECKS = {"sides": check_sides, "units": check_units, "sight": check_sight, "turns": check_turns, "marks": check_marks,
          "chat": check_chat, "gifts": check_gifts}


def play(tag, split, asker, checks=tuple(CHECKS), more=None):
    """One battle of `split`: the checks, equal battles, `more(p)` when given, and the end by ABORT of seat `asker`.
    Prints one line per check, returns the names of those that failed."""
    bad = []

    def step(name, run):
        try:
            run()
            print(f"PASS {tag}-{name}", flush=True)
        except Exception as e:
            bad.append(f"{tag}-{name}")
            print(f"FAIL {tag}-{name}: {type(e).__name__}: {str(e)[:700]}", flush=True)

    with party.Party(tag, players=len(split)) as p:
        start(p, split)
        both_sides = "X" in split and "A" in split
        for name in checks:
            if name in ("marks", "chat", "gifts") and not both_sides:
                continue
            step(name, lambda: CHECKS[name](p, split))
        step("equal", lambda: (p.assert_battles_equal(tag), p.assert_no_desync(tag)))
        if more:
            step("more", lambda: more(p))

        def give_up():
            if split[asker] == "A" and both_sides:
                aliens_turn(p, split)
            check_giving_up(p, split, asker)
        step("giving_up", give_up)
        step("page", lambda: check_page(p, split, asker))
    return bad
