"""An upgraded Separate campaign: every soldier has the right owner, or is gone.

The previous co-op build kept one world per player and never stored whose a
soldier was. The old save here is fixtures/separate_host_autosave.asav (the
host's geoscape autosave, the client's world inside it) with what such a save
also holds when the campaign has gone on for a while:

  copy      The autosave after a battle was written before the build removed the
            battle copies of the other player's soldiers: a copy of the client's
            soldier GUEST sits on the host's craft (coop 1, owner 999), and the
            copy of another one, who died in that battle, is in the host's
            memorial.
  fallen    A soldier the host lost earlier is in its memorial, without an owner.
  transit   A soldier the host hired, and one the client hired, are still on
            their way to their base, without an owner.

Rows:

  file      The upgraded file: no battle copy is left, the client's own GUEST is
            there once, the host's fallen soldier and both hired soldiers have
            the owner of their base.
  copy, memorial, arrival  The two players resume the campaign from a file an
            older version of this upgrade wrote (the same three things are wrong
            in it, whatever this build's upgrade does): GUEST exists once and is
            the client's on both machines, the host's memorial lists its fallen
            soldier, and each hired soldier arrives as its base owner's on both
            machines and is in that player's soldier list.

Every row is checked and reported before the test fails.

Run:  py -3 tools/coop_test/test_separate_upgrade_soldiers.py
Exit 0 = pass; anything else = failure.
"""

import base64
import copy
import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo
import session
from harness import GameClient, make_user_dir, shutdown_clients

SILENT_SKIP = "loads a campaign that two players saved, so a third one has no place in it"

LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "separate_host_autosave.asav")
OLD_SAVE = "old_campaign.sav"
UPGRADED = "old_campaign_upgraded.sav"
DAMAGED = "upgraded_before.sav"
GUEST = "Guest Zzz"            # the client's soldier who fought from the host's craft
GUEST_FALLEN = "Guest Fallen"  # the client's soldier who died in that battle
FALLEN = "Host Fallen"         # the soldier the host lost earlier
HOST_HIRE = "Host Hire"        # still on the way to the host's base
CLIENT_HIRE = "Client Hire"    # still on the way to the client's base
# Two hours: both players see the hired soldiers as still in transit when the
# campaign comes up, and a short run of the clock brings them in.
TRANSIT_HOURS = 2
UNOWNED = 999


def docs(text):
    header, body = list(yaml.load_all(text, Loader=LOADER))
    return header, body


def read(path):
    with open(path, "r", encoding="utf-8") as f:
        return docs(f.read())


def write(path, header, body):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        yaml.safe_dump_all([header, body], f, sort_keys=False, allow_unicode=True)


def new_soldier(model, sid, name, **extra):
    s = copy.deepcopy(model)
    s.update({"id": sid, "name": name, "coopname": name, "coop": 0, "ownerplayerid": UNOWNED, "coopbase": -1})
    s.pop("craft", None)
    s.update(extra)
    return s


def old_save_text():
    """The old save described at the top of this file."""
    header, body = read(FIXTURE)
    entry = body["coopClientSaves"][0]
    client_header, client_body = docs(base64.b64decode(entry["blob"]).decode("utf-8"))
    host_base, client_base = body["bases"][0], client_body["bases"][0]
    model = host_base["soldiers"][0]
    death = {"time": copy.deepcopy(header["time"])}
    crew_seat = copy.deepcopy(next(s["craft"] for s in host_base["soldiers"] if s.get("craft")))

    host_base["transfers"] = [{"hours": TRANSIT_HOURS, "soldier": new_soldier(model, 20, HOST_HIRE)}]
    client_base["transfers"] = [{"hours": TRANSIT_HOURS, "soldier": new_soldier(model, 20, CLIENT_HIRE)}]
    # The client's own GUEST, and the copy of it the host's file still holds after the battle.
    client_base["soldiers"].append(new_soldier(model, 9, GUEST))
    host_base["soldiers"].append(new_soldier(model, 9, GUEST, coop=1, craft=crew_seat, missions=3, kills=2))
    client_body["deadSoldiers"] = [new_soldier(model, 10, GUEST_FALLEN, death=copy.deepcopy(death))]
    body["deadSoldiers"] = [new_soldier(model, 21, FALLEN, death=copy.deepcopy(death)),
                            new_soldier(model, 10, GUEST_FALLEN, coop=1, death=copy.deepcopy(death))]
    for world in (body, client_body):
        world["ids"]["STR_SOLDIER"] = max(world["ids"].get("STR_SOLDIER", 1), 30)
    entry["blob"] = base64.b64encode(yaml.safe_dump_all(
        [client_header, client_body], sort_keys=False, allow_unicode=True).encode("utf-8")).decode("ascii")
    return header, body


def soldier_rows(body):
    """(where, name, coop, owner) of every soldier of a save."""
    rows = []
    for base in body["bases"]:
        for s in base.get("soldiers") or []:
            rows.append((base["name"], s["name"], s.get("coop", 0), s.get("ownerplayerid", UNOWNED)))
        for t in base.get("transfers") or []:
            if t.get("soldier"):
                s = t["soldier"]
                rows.append((base["name"] + " transfer", s["name"], s.get("coop", 0), s.get("ownerplayerid", UNOWNED)))
    for s in body.get("deadSoldiers") or []:
        rows.append(("memorial", s["name"], s.get("coop", 0), s.get("ownerplayerid", UNOWNED)))
    return rows


class Rows:
    def __init__(self):
        self.fails = []

    def check(self, row, ok, detail):
        print(("PASS " if ok else "FAIL ") + f"{row}: {detail}")
        if not ok:
            self.fails.append(row)


def check_file(rows, body):
    all_rows = soldier_rows(body)

    def of(name):
        return [r for r in all_rows if r[1] == name]
    copies = [r for r in all_rows if r[2] != 0 and r[3] == UNOWNED]
    rows.check("file copies", not copies, f"battle copies left in the upgraded file: {copies}")
    guest = of(GUEST)
    rows.check("file guest", [r[3] for r in guest] == [1], f"{GUEST} (want one, owner 1): {guest}")
    gone = of(GUEST_FALLEN)
    rows.check("file fallen guest", gone == [("memorial", GUEST_FALLEN, 0, 1)],
               f"{GUEST_FALLEN} (want one, the client's memorial entry): {gone}")
    fallen = of(FALLEN)
    rows.check("file fallen", fallen == [("memorial", FALLEN, 0, 0)], f"{FALLEN} (want owner 0): {fallen}")
    hires = of(HOST_HIRE) + of(CLIENT_HIRE)
    rows.check("file transit", hires == [("HostBase transfer", HOST_HIRE, 0, 0),
                                         ("ClientBase transfer", CLIENT_HIRE, 0, 1)],
               f"hired soldiers (want owner 0 and 1): {hires}")


def damage(path, out):
    """The file an older version of the upgrade wrote from the old save: the battle copies are still in it, and the
    host's fallen soldier and the hired soldiers have no owner."""
    header, body = read(path)
    _, old = old_save_text()
    host_base = next(b for b in body["bases"] if b["name"] == "HostBase")

    def is_copy(s):
        return s.get("coop", 0) != 0 and s.get("ownerplayerid", UNOWNED) == UNOWNED
    if not any(is_copy(s) for s in host_base["soldiers"]):
        host_base["soldiers"] += [s for s in old["bases"][0]["soldiers"] if is_copy(s)]
    dead = body["deadSoldiers"]
    if not any(is_copy(s) for s in dead):
        dead[:0] = [s for s in old["deadSoldiers"] if is_copy(s)]
    for s in dead:
        if s["name"] == FALLEN:
            s["ownerplayerid"] = UNOWNED
    for base in body["bases"]:
        for t in base.get("transfers") or []:
            if t.get("soldier"):
                t["soldier"]["ownerplayerid"] = UNOWNED
    write(out, header, body)


def live_rows(gc):
    """Sorted (base, name, owner) of every soldier in a base on `gc`."""
    return sorted((b["name"], s["name"], s["owner"])
                  for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"])


def open_soldiers(gc, base):
    gc.ok({"cmd": "open_soldiers", "base": base})
    gc.wait_for("soldier list", lambda: session.has_state(gc, "SoldiersState"), timeout=20, interval=0.05)


def close_screen(gc, state):
    r = session.click_widget_ready(gc, "OK")
    assert r.get("ok"), f"the OK of {state} was not clicked: {r}"
    gc.wait_for(f"{state} closed", lambda: not session.has_state(gc, state), timeout=20, interval=0.05)


def listed_names(gc):
    """The names in the list of the top screen."""
    lists = [x for x in gc.ok({"cmd": "top_lists"})["lists"] if x["visible"]]
    return [row[0] for row in lists[0]["rows"]]


def soldier_list(gc, base):
    """The names the player sees in the soldier list of `base`."""
    open_soldiers(gc, base)
    names = listed_names(gc)
    close_screen(gc, "SoldiersState")
    return names


def memorial_names(gc, base):
    """The names the player sees in the memorial, opened from the soldier list of `base`."""
    open_soldiers(gc, base)
    r = session.click_widget_ready(gc, "MEMORIAL")
    assert r.get("ok"), f"the memorial button was not clicked: {r}"
    gc.wait_for("memorial", lambda: session.has_state(gc, "SoldierMemorialState"), timeout=20, interval=0.05)
    names = listed_names(gc)
    close_screen(gc, "SoldierMemorialState")
    close_screen(gc, "SoldiersState")
    return names


def main():
    rows = Rows()
    host_dir = make_user_dir("sep_upgrade_soldiers_host")
    folder = os.path.join(host_dir, "xcom1")
    for name in (OLD_SAVE, UPGRADED, DAMAGED):
        if os.path.exists(os.path.join(folder, name)):
            os.remove(os.path.join(folder, name))
    header, body = old_save_text()
    write(os.path.join(folder, OLD_SAVE), header, body)
    host = GameClient("host", None, host_dir)
    client = GameClient("client", None, make_user_dir("sep_upgrade_soldiers_client"))
    try:
        host.spawn(); client.spawn(); host.connect(); client.connect()
        r = host.ok({"cmd": "upgrade_run", "host": OLD_SAVE})
        assert r.get("success") is True, f"the upgrade failed: {r}"
        print("upgrade report:", " | ".join(r["reportTexts"]))
        _, upgraded = read(os.path.join(folder, UPGRADED))
        check_file(rows, upgraded)

        damage(os.path.join(folder, UPGRADED), os.path.join(folder, DAMAGED))
        session.resume_campaign(host, client, DAMAGED, port="47975")
        geo.slow_clock(host, client)
        for gc, label in ((host, "host"), (client, "client")):
            got = [r for r in live_rows(gc) if r[1] == GUEST]
            rows.check(f"copy {label}", [r[2] for r in got] == [1], f"{GUEST} (want one, owner 1): {got}")
            unowned = [r for r in live_rows(gc) if r[2] == UNOWNED]
            rows.check(f"copy {label} unowned", not unowned, f"soldiers without an owner: {unowned}")
        names = memorial_names(host, "HostBase")
        rows.check("memorial host", names == [FALLEN], f"the host's memorial lists {names}, want {[FALLEN]}")
        names = memorial_names(client, "ClientBase")
        rows.check("memorial client", names == [GUEST_FALLEN],
                   f"the client's memorial lists {names}, want {[GUEST_FALLEN]}")

        geo.skip_ingame_time(host, client, TRANSIT_HOURS * 60 + 30)
        for gc, label in ((host, "host"), (client, "client")):
            got = [r for r in live_rows(gc) if r[1] in (HOST_HIRE, CLIENT_HIRE)]
            want = [("ClientBase", CLIENT_HIRE, 1), ("HostBase", HOST_HIRE, 0)]
            rows.check(f"arrival {label}", got == want, f"arrived {got}, want {want}")
        for gc, label, base, name in ((host, "host", "HostBase", HOST_HIRE),
                                      (client, "client", "ClientBase", CLIENT_HIRE)):
            shown = soldier_list(gc, base)
            rows.check(f"arrival list {label}", name in shown, f"{label}'s soldier list shows {shown}, want {name} in it")
    finally:
        shutdown_clients(host, client)
    if rows.fails:
        print(f"FAIL test_separate_upgrade_soldiers: {len(rows.fails)} row(s): {rows.fails}")
        sys.exit(1)
    print("ALL PASS test_separate_upgrade_soldiers")


if __name__ == "__main__":
    main()
