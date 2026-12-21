"""PvP campaign where the host plays the aliens (game mode 3), with ROSIGMA: the month-zero Strategy Selection window.

ROSIGMA's month-zero arc script finishes STR_PICK_STRATEGY ("Strategy Selection") and opens its Ufopaedia article: the
window where the X-COM player learns it must pick a strategy. On the host's one world month zero runs on the host,
after RESUME. The window belongs to the X-COM player, so it shows on the X-COM client only, never on the alien host,
and the topic is finished in the host's world and in the client's replica.

Local only (local_only_tests.json): it needs the 40K and ROSIGMA mods (OXC_40K_MOD / OXC_ROSIGMA_MOD). Without them it
exits non-zero with a "needs ... at <path>" message.

Row and cells:
  month_zero_event (key 53327)
    month_zero_event  after the host's RESUME, the X-COM client showed the STR_PICK_STRATEGY article at least once and
                      the host never; STR_PICK_STRATEGY is researched on both machines
    only_release_articles  after the host's RESUME, the X-COM client's article windows are STR_PICK_STRATEGY and no
                      other article, and the host shows no article window

Every Ufopaedia article and other window that opens on either machine after RESUME is recorded (machine, window,
article id) and closed with dismiss_popup until both machines are on a clean geoscape (bound SETTLE_S); the record is in
EVIDENCE. One PASS / FAIL line per cell, one EVIDENCE line per row. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_host_aliens_rosigma.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import test_pvp_host_aliens_start as HA  # noqa: E402
from test_separate_campaign_three_month_factions import MOD_40K, MOD_ROSIGMA, require_mods  # noqa: E402

KEY = "53327"
CHOICE = "STR_PICK_STRATEGY"
SETTLE_S, CALM_S, MOD_CONNECT_S = 90, 3, 300
q, top, stack = HA.q, HA.top, HA.stack


def boot(row):
    mods = (MOD_40K, MOD_ROSIGMA)
    row.host = GameClient("host", None, make_user_dir(f"pvpha_{row.name}_host", mods=mods))
    row.client = GameClient("client", None, make_user_dir(f"pvpha_{row.name}_client", mods=mods))
    row.host.spawn(); row.host.connect(timeout=MOD_CONNECT_S)
    row.client.spawn(); row.client.connect(timeout=MOD_CONNECT_S)
    return row.host, row.client


def settle(host, client):
    """Close every window on both machines until both tops are GeoscapeState with no CoopState for CALM_S seconds.
    Presses RESUME on a host wait dialog (60 / 62). Returns (windows seen, settled, seconds)."""
    seen, t0, calm_since = [], time.time(), None
    while time.time() - t0 < SETTLE_S:
        HA.close_profiles(host, client)
        clean = True
        for name, gc in (("host", host), ("client", client)):
            st = stack(gc)
            if st and st[-1] == "GeoscapeState" and "CoopState" not in st:
                continue
            clean = False
            if not st:
                continue
            if st[-1] == "CoopState":
                d = HA.dialog(gc)
                if name == "host" and d.get("code") in (HA.WAIT_BASES, HA.WAIT_PLAYERS) and d.get("backVisible") is True:
                    q(gc, "coop_dialog_back")
                    seen.append((name, "CoopState", d.get("code")))
                continue
            if st[-1] == "GeoscapeState":
                continue
            r = q(gc, "dismiss_popup")
            seen.append((name, st[-1], r.get("article") or r.get("handled") or r.get("error")))
        if clean:
            calm_since = calm_since or time.time()
            if time.time() - calm_since >= CALM_S:
                return seen, True, round(time.time() - t0, 2)
        else:
            calm_since = None
        time.sleep(0.25)
    return seen, False, round(time.time() - t0, 2)


def row_month_zero_event(row):
    host, client = boot(row)
    hmark, cmark = HA.log_mark(host), HA.log_mark(client)
    steps = PF.start_pvp_campaign_steps(host, client, KEY, alien_player="host")
    if next(steps) != "started":
        raise RuntimeError("first step is not started")
    if next(steps) != "named":
        raise RuntimeError("second step is not named")
    naming = HA.at_naming(client)
    mbad, merged, ms = HA.wait_merged(host, naming)
    row.ev.update(naming=naming, merged=merged, mergedS=ms, mergedProblems=mbad)
    if next(steps) != "resumed":
        raise RuntimeError("third step is not resumed")
    seen, done, s = settle(host, client)
    hp = [p for p in HA.pushes(host, hmark) if p.startswith("Article")]
    cp = [p for p in HA.pushes(client, cmark) if p.startswith("Article")]
    researched = {n: q(gc, "is_researched", topic=CHOICE).get("researched") for n, gc in (("host", host),
                                                                                         ("client", client))}
    row.ev.update(windows=seen, settled=done, settleS=s, hostArticlePushes=hp, clientArticlePushes=cp,
                  researched=researched, host=HA.side(host), client=HA.side(client))
    on_client = sum(1 for m, _, a in seen if m == "client" and a == CHOICE)
    on_host = sum(1 for m, _, a in seen if m == "host" and a == CHOICE)
    bad = [] if on_client >= 1 else [f"the X-COM client never showed the {CHOICE} article"]
    bad += [] if on_host == 0 else [f"the host showed the {CHOICE} article {on_host} times"]
    bad += [f"{CHOICE} not researched on the {n}" for n, v in researched.items() if v is not True]
    bad += [] if done else [f"no clean geoscape on both machines within {SETTLE_S} s ({stack(host)} / {stack(client)})"]
    row.check("month_zero_event", bad, f"the {CHOICE} article showed {on_client} times on the X-COM client and never on "
              f"the host; researched on both")
    client_articles = [a for m, w, a in seen if m == "client" and str(w).startswith("Article")]
    host_articles = [a for m, w, a in seen if m == "host" and str(w).startswith("Article")]
    bad = [] if set(client_articles) == {CHOICE} else [
        f"the X-COM client's article windows were {client_articles} (want {CHOICE} only)"]
    bad += [] if not host_articles else [f"the host's article windows were {host_articles} (want none)"]
    row.check("only_release_articles", bad, f"the X-COM client's article windows were {client_articles}, the host's "
              f"none")


ROWS = {"month_zero_event": (row_month_zero_event, ["month_zero_event", "only_release_articles"])}


if __name__ == "__main__":
    require_mods()
    HA.run_rows(ROWS, sys.argv[1:] or list(ROWS), "host plays the aliens, ROSIGMA: the month-zero window")
