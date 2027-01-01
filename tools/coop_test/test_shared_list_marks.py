"""test_shared_list_marks.py: on every list that the players of a SHARED campaign edit together, a plus sign in the
colour of each player who changed a row stands after the item's name, and the line "Also on this screen" names the
other players in their colours.

  Lists: Sell/Sack, Purchase/Hire, Transfer and Alien Containment. Colours by seat: 0 green (the host), 1 blue.

  sell_marks (1) the client sets X: both screens show the client's sign on X and none on Y.
             (2) the host changes X too: both screens show both signs on X, host first, and the same amount and total.
             (3) the host sets Y: both screens show the host's sign on Y (a player sees its own sign too).
             (4) the category filter is changed and back: X and Y keep their signs.
             (5) the setting is off on the client: no sign there, the host still shows them, and the amounts stay.
                 On again: the signs are back.
             (6) X goes back to 0 and the host sets it again: only the host's sign, on both.
             (7) each screen's line names the other player in that player's colour.
             (8) the host's OK: the client's rebuilt list has no sign.
  purchase_marks, transfer_marks, containment_marks: both players change one row, both screens show both signs, the
             other player's row colour is the plain one of a changed row.
  late_confirm: the client's OK of a list that the host sold two sales ago counts as done. It never sells the list the
             host is filling now.
  other_players_soldier: an order of the client that marks a soldier of the host on the Transfer or the Sell list changes
             nothing. The client's own soldier is marked, and the OK sacks that one only.

The signs are read from the drawn pixels of the name cell (screen_rows {marks}), never from the list's data.
Exit 0 = all rows pass, 2 = a row failed.
"""

import sys
import time

import harness
import test_shared_selection as selection
import test_shared_selection_presence as pres
import test_shared_selection_purchase as pur
import test_shared_selection_screens as scr

X, Y, RIFLE, L = selection.X, selection.Y, scr.RIFLE, scr.L
SEL_S, SCREEN_S = selection.SEL_S, selection.SCREEN_S
SEL_KEY = selection.SEL_KEY
OPTION = "coopShowListEditors"
HOST, CLIENT = 0, 1
PORT = "47431"


def rows(gc):
    return scr.rows(gc, marks=True)


def item_row(r, item):
    return next((row for row in r.get("rows") or [] if row.get("item") == item), {})


def seats(drawn):
    """The seats that the hook reads from the colours on the screen: there the client has its real number."""
    real = harness.CLIENT_SEAT
    return drawn and [{real: 1, 1: real}.get(seat, seat) for seat in drawn]


def marks(r, item):
    return seats(item_row(r, item).get("marks"))


def all_marks(r):
    return {row.get("item") or (row.get("cells") or [""])[0]: seats(row["marks"]) for row in r.get("rows") or [] if row.get("marks")}


def want_marks(gcs, want, ctx, key, timeout=SEL_S):
    """Every machine in gcs shows exactly the signs `want` {item: [seats, left to right]} and no other."""
    last = {}

    def shown():
        for gc in gcs:
            last[gc.name] = all_marks(rows(gc))
        return all(last[gc.name] == want for gc in gcs), dict(last)
    ok, got, secs = scr.poll(shown, timeout)
    ctx[key] = {"ok": ok, "want": want, "got": got, "secs": secs}
    return [] if ok else [f"plus signs by row {got} {timeout}s on (want {want} on {[gc.name for gc in gcs]}; "
                          f"0 = the host's green, 1 = the client's blue)"]


def show(gcs, item):
    """Scroll each machine's list until item's row is in view (the signs are read from the screen)."""
    for gc in gcs:
        gc.ok({"cmd": "screen_rows", "show": item})


def option(gc, on):
    r = gc.cmd({"cmd": "set_option", "name": OPTION, "value": on})
    return [] if r.get("ok") and r.get("value") is on else [f"{gc.name}: set_option {OPTION} {on} answered {r}"]


def plain_changed_colour(gcs, item, ctx, key, in_second_colour=True):
    """The row of an item whose amount is above 0 is drawn in the list's changed-row colour, whoever changed it: never
    in the buttons' colour. (The containment list keeps its first colour until none of a kind is left.)"""
    got = {}
    for gc in gcs:
        r = rows(gc)
        got[gc.name] = {"color": item_row(r, item).get("color"), "changed": r.get("secondaryColor"),
                        "buttons": r.get("highlightColor")}
    ctx[key] = got
    ok = all(v["color"] is not None and v["color"] != v["buttons"] and (v["color"] == v["changed"]) == in_second_colour
             for v in got.values())
    return [] if ok else [f"{item}'s row colour {got} (want the list's changed-row colour on every machine)"]


def pick_filter(gc, index, ctx, key):
    """Pick row `index` of the open list screen's category filter with two real clicks: the filter, then its row."""
    widgets = gc.ok({"cmd": "list_widgets"})["widgets"]
    box = next(w for w in widgets if "ComboBox" in w["type"] and w["visible"])
    nth = [w["idx"] for w in widgets if w["interactive"] and w["visible"]].index(box["idx"])
    r = gc.ok({"cmd": "click_widget", "nth": nth})
    time.sleep(0.4)
    scale = r["winY"] / float(r["baseY"])
    gc.ok({"cmd": "inject_input", "kind": "click", "x": r["winX"],
           "y": int((box["y"] + box["h"] + 3 + 8 * index + 4) * scale)})

    def picked():
        w = next(w for w in gc.ok({"cmd": "list_widgets"})["widgets"] if w["idx"] == box["idx"])
        return w.get("selected") == index, w.get("selected")
    ok, got, _ = scr.poll(picked, SEL_S)
    ctx[key] = got
    return [] if ok else [f"{gc.name}'s category filter stands on {got} (want {index})"]


def total_text(r):
    return next((t for t in r.get("texts") or [] if t.startswith("VALUE OF SALES")), None)


def names_in_colour(gc, name, seat):
    items = rows(gc).get("textItems") or []
    return any(t.get("text") == name and t.get("visible") is True and seats(t.get("seats")) == [seat] for t in items), [
        {k: t.get(k) for k in ("text", "visible", "seats")} for t in items if name in str(t.get("text"))]


# ===================== rows =====================


def sell_marks_cells(host, client, ctx):
    both = (host, client)
    names = scr.boot_of(ctx)["names"]

    def c1():
        selection.row_start(host, client, ctx)
        show(both, X)
        return (selection.set_ok(client, 2, ctx, "c1set", item=X) or selection.cross(host, X, 2, ctx, "c1host")
                or want_marks(both, {X: [CLIENT]}, ctx, "c1marks"))

    def c2():
        f = (selection.set_ok(host, 3, ctx, "c2set", item=X) or selection.cross(client, X, 3, ctx, "c2client")
             or want_marks(both, {X: [HOST, CLIENT]}, ctx, "c2marks"))
        if f:
            return f
        t = {gc.name: total_text(rows(gc)) for gc in both}
        ctx["c2totals"] = t
        if not t["host"] or t["host"] != t["client"]:
            return [f"the screens' totals {t} (want equal)"]
        return plain_changed_colour(both, X, ctx, "c2colour")

    def c3():
        return (selection.set_ok(host, 1, ctx, "c3set", item=Y) or selection.cross(client, Y, 1, ctx, "c3client")
                or want_marks(both, {X: [HOST, CLIENT], Y: [HOST]}, ctx, "c3marks"))

    def c4():
        for value in (1, 0):
            f = pick_filter(client, value, ctx, f"c4filter{value}")
            if f:
                return f
        show((client,), X)   # a filter starts at the top of the list
        return want_marks((client,), {X: [HOST, CLIENT], Y: [HOST]}, ctx, "c4marks")

    def c5():
        f = option(client, False) or want_marks((client,), {}, ctx, "c5off")
        f = f or want_marks((host,), {X: [HOST, CLIENT], Y: [HOST]}, ctx, "c5host")
        if not f:
            a = {i: selection.amount(client, i) for i in (X, Y)}
            ctx["c5amounts"] = a
            f = [] if a == {X: 3, Y: 1} else [f"the client's amounts {a} with the setting off (want X 3, Y 1)"]
        on = option(client, True)
        return f or on or want_marks((client,), {X: [HOST, CLIENT], Y: [HOST]}, ctx, "c5on")

    def c6():
        return (selection.set_ok(client, 0, ctx, "c6zero", item=X) or selection.cross(host, X, 0, ctx, "c6hostZero")
                or want_marks(both, {Y: [HOST]}, ctx, "c6none")
                or selection.set_ok(host, 1, ctx, "c6set", item=X) or selection.cross(client, X, 1, ctx, "c6client")
                or want_marks(both, {X: [HOST], Y: [HOST]}, ctx, "c6marks"))

    def c7():
        f = []
        for gc, name, seat in ((host, names[CLIENT], CLIENT), (client, names[HOST], HOST)):
            ok, got, _ = scr.poll(lambda gc=gc, name=name, seat=seat: names_in_colour(gc, name, seat), SEL_S)
            ctx[f"c7{gc.name}"] = got
            if not ok:
                f.append(f"{gc.name}'s line does not name {name} in seat {seat}'s colour (text items {got})")
        return f

    def c8():
        ctx["c8click"] = selection.click(host, selection.SELL_OK)
        return (selection.gone(host, ctx, "c8hostGone")
                or selection.stays_rebuilt(client, X, ctx["stock0"]["client"][X] - 1, ctx, "c8clientRebuilt")
                or show((client,), X)
                or want_marks((client,), {}, ctx, "c8marks"))
    return [
        ("1 the client's sign stands on its row on both screens", c1),
        ("2 both players changed the row: both signs, host first, same amount and total", c2),
        ("3 the host's own row carries the host's sign on both screens", c3),
        ("4 the signs stay after the category filter is changed", c4),
        ("5 the setting hides the signs on one machine only", c5),
        ("6 a row that went back to 0 starts without signs", c6),
        ("7 the line names the other player in that player's colour", c7),
        ("8 the sale clears the signs", c8),
    ]


def close_screens(host, client):
    """Cancel on every list screen that an earlier row left open."""
    for gc in (host, client):
        for _ in range(3):
            top = selection.top(gc)
            if top not in scr.SCREENS + ("PurchaseState",):
                break
            selection.click(gc, scr.CANCEL)
            scr.wait_until(lambda gc=gc, top=top: selection.top(gc) != top, SCREEN_S)


def two_signs_cells(host, client, ctx, start, item, amounts, amount_of, in_second_colour=True):
    """Both players change `item`'s row on one kind of screen."""
    both = (host, client)

    def c1():
        close_screens(host, client)
        start()
        show(both, item)
        f = scr.set_ok(client, amounts[0], ctx, "c1set", item=item)
        ok, got, _ = scr.poll(lambda: (lambda a: (a == amounts[0], a))(amount_of(host)), SEL_S)
        return f or ([] if ok else [f"the host's {item} amount {got} (want {amounts[0]})"]) or want_marks(
            both, {item: [CLIENT]}, ctx, "c1marks")

    def c2():
        f = scr.set_ok(host, amounts[1], ctx, "c2set", item=item)
        ok, got, _ = scr.poll(lambda: (lambda a: (a == amounts[1], a))(amount_of(client)), SEL_S)
        return f or ([] if ok else [f"the client's {item} amount {got} (want {amounts[1]})"]) or want_marks(
            both, {item: [HOST, CLIENT]}, ctx, "c2marks") or plain_changed_colour(both, item, ctx, "c2colour", in_second_colour)
    return [
        ("1 the client's sign stands on its row on both screens", c1),
        ("2 both players changed the row: both signs on both screens", c2),
    ]


def purchase_marks_cells(host, client, ctx):
    return two_signs_cells(host, client, ctx, lambda: pur.buy_start(host, client, ctx), X, (2, 3),
                           lambda gc: pur.pamount(gc, X))


def transfer_marks_cells(host, client, ctx):
    return two_signs_cells(host, client, ctx, lambda: scr.xfer_start(host, client, ctx, scr.boot_of(ctx)), RIFLE, (2, 3),
                           lambda gc: scr.amount(gc, RIFLE, False))


def containment_marks_cells(host, client, ctx):
    def start():
        scr.hygiene(host, client, ctx)
        scr.open_cont(host, client, ctx)
    cells = two_signs_cells(host, client, ctx, start, L, (1, 2), lambda gc: scr.amount(gc, L, True), False)
    return cells


def other_players_soldier_cells(host, client, ctx):
    """An order from the client that marks a soldier of the host on the Sell list and on the Transfer list."""
    m = (host, client)
    own = scr.soldier_of(ctx)["id"]

    def rows_of(gc, key):
        return selection.sel_rows(gc, key)

    def mark(key, soldier):
        client.ok({"cmd": "shared_cmd", "jcmd": "sel_set", "baseId": 0,
                   "payload": {"key": key, "row": f"s:{soldier}", "amount": 1, "eseq": 900000 + soldier}})

    def c1():
        close_screens(host, client)
        mine = [s for s in selection.roster(host) if s.get("owner") == 0 and not s.get("dead")]
        if not mine:
            return ["no soldier of the host at the first base"]
        ctx["hosts"] = mine[0]["id"]
        if mine[0].get("craftId", -1) != -1:
            host.ok({"cmd": "craft_assign", "craft_id": mine[0]["craftId"], "soldier_id": mine[0]["id"], "on": False})

        def off():
            v = {gc.name: [s.get("craftId") for s in selection.roster(gc) if s.get("id") == ctx["hosts"]] for gc in m}
            return all(x == [-1] for x in v.values()), v
        ok, got, _ = scr.poll(off, SCREEN_S)
        return [] if ok else [f"the host's soldier is not off its craft: {got}"]

    def c2():
        scr.xfer_start(host, client, ctx, scr.boot_of(ctx))
        mark(scr.XFER_KEY, ctx["hosts"])
        mark(scr.XFER_KEY, own)
        want = {f"s:{own}": 1}
        ok, got, _ = scr.poll(lambda: (lambda v: (all(x == want for x in v.values()), v))(
            {gc.name: rows_of(gc, scr.XFER_KEY) for gc in m}), SEL_S)
        ctx["c2list"] = got
        return [] if ok else [f"the Transfer list {got} (want only the client's own soldier: {want})"]

    def c3():
        close_screens(host, client)
        selection.row_start(host, client, ctx)
        mark(SEL_KEY, ctx["hosts"])
        mark(SEL_KEY, own)
        want = {f"s:{own}": 1}
        ok, got, _ = scr.poll(lambda: (lambda v: (all(x == want for x in v.values()), v))(
            {gc.name: rows_of(gc, SEL_KEY) for gc in m}), SEL_S)
        ctx["c3list"] = got
        return [] if ok else [f"the Sell list {got} (want only the client's own soldier: {want})"]

    def c4():
        ctx["c4click"] = selection.click(client, selection.SELL_OK)
        f = selection.gone(client, ctx, "c4gone")

        def left():
            v = {gc.name: sorted(s["id"] for s in selection.roster(gc) if s.get("id") in (own, ctx["hosts"])) for gc in m}
            return all(x == [ctx["hosts"]] for x in v.values()), v
        ok, got, _ = scr.poll(left, SCREEN_S)
        ctx["c4left"] = got
        return f or ([] if ok else [f"soldiers left {got} (want the host's {ctx['hosts']} kept, the client's {own} gone)"])
    return [
        ("1 a soldier of the host stands at the base", c1),
        ("2 the Transfer list takes the client's own soldier only", c2),
        ("3 the Sell list takes the client's own soldier only", c3),
        ("4 the client's OK sacks its own soldier only", c4),
    ]


def late_confirm_cells(host, client, ctx):
    """The client's OK of a list that was sold two sales ago, while the host has a new list open."""
    m = (host, client)

    def host_sells(amount, tag):
        """The host alone sells `amount` of Y while the client hears nothing."""
        host.ok({"cmd": "open_screen", "screen": "sell"})
        ok, _ = scr.wait_until(lambda: selection.screen_ready(host), SCREEN_S)
        if not ok:
            return ["the host's Sell screen did not open"]
        return selection.set_ok(host, amount, ctx, tag, item=Y)

    def c1():
        close_screens(host, client)
        selection.row_start(host, client, ctx)
        ctx["before"] = {i: selection.stock(host, i) for i in (X, Y)}
        f = selection.set_ok(client, 2, ctx, "c1set", item=X) or selection.cross(host, X, 2, ctx, "c1host")
        if f:
            return f
        if selection.hold(client, True) is not True:
            return ["the client's results could not be held back"]
        ctx["c1click"] = selection.click(host, selection.SELL_OK)
        return selection.gone(host, ctx, "c1hostGone")

    def c2():
        f = host_sells(1, "c2set")
        if f:
            return f
        ctx["c2click"] = selection.click(host, selection.SELL_OK)
        return selection.gone(host, ctx, "c2hostGone") or host_sells(2, "c2third")

    def c3():
        ctx["c3click"] = selection.click(client, selection.SELL_OK)
        time.sleep(0.5)
        selection.hold(client, False)
        f = selection.gone(client, ctx, "c3gone")
        if f:
            return f
        time.sleep(1.0)
        ctx["c3hostScreen"] = {"top": selection.top(host), "Y": selection.amount(host, Y)}
        got = {gc.name: {i: selection.stock(gc, i) for i in (X, Y)} for gc in m}
        want = {X: ctx["before"][X] - 2, Y: ctx["before"][Y] - 1}
        ctx["c3stock"] = {"got": got, "want": want}
        if any(v != want for v in got.values()):
            return [f"stock {got} after the late OK (want {want} on both: that list was sold before)"]
        return [] if ctx["c3hostScreen"] == {"top": "SellState", "Y": 2} else [
            f"the host's new list {ctx['c3hostScreen']} (want it still open with 2)"]

    def c4():
        selection.hold(client, False)
        return []
    return [
        ("1 the host sells the shared list, the client has not heard of it", c1),
        ("2 the host sells a second list and starts a third", c2),
        ("3 the client's late OK sells nothing", c3),
        ("4 the results are let through again", c4),
    ]


def pre(js, ctx):
    """Two bases, the containment with live aliens, a soldier of the client off its craft, the players' names."""
    scr.xfer_pre(js, ctx)
    scr.cont_pre(js, ctx)


ROWS = (("sell_marks", sell_marks_cells), ("transfer_marks", transfer_marks_cells),
        ("containment_marks", containment_marks_cells), ("purchase_marks", purchase_marks_cells),
        ("late_confirm", late_confirm_cells), ("other_players_soldier", other_players_soldier_cells))


def main():
    t0, results, walls = time.time(), {}, {}
    scr.run_boot("list_marks", "shared_list_marks", PORT, scr.bring_up_sel, pre, ROWS, False, results, walls,
                 prefix="shared_list_marks")
    passed, failed = [r for r, _ in ROWS if results.get(r)], [r for r, _ in ROWS if not results.get(r)]
    print(f"\ntest_shared_list_marks: {len(passed)}/{len(ROWS)} passed (pass={passed} fail={failed}) in "
          f"{time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
