"""The desync and crash report window over a geoscape popup that holds a partner base the host removes: the popup still
closes, and the window stays on top with the same report.
The report window can open over any screen: a desync report in Ask every time (the default setting) opens it at once, and
a click on the corner notice opens it over whatever is on top. Before the host's base delete, coopCloseMirrorHolders
closes the popups that hold the base, but only when every screen above them is such a popup; with the report window on
top it closed nothing, and the delete went ahead, so the popup kept the freed base. When the player then closed the
window, the popup was back on top, and its OK sent a craft order made from the freed object. The fix
(CoopReportLift) closes the window, closes the popups, and opens the window again on top with the same report and the
same setting to save. Probe popup_mirror_check (PMC, read-only pointer compares on the client): holders = states
holding a target, dangling = those holding one in no live list.
ONE boot (key KEY, dirs report_window_holders_*, campaign_mode "coop"), staged as test_removed_base_holders stages its
row (its helpers are imported): spawn + connect; session.new_campaign; geo_set_speed idx 0 both; the window mapping per
machine (real INTERCEPT + CANCEL); the host's build_new_base HostBase3 at BASE3_POS + real GEOSCAPE, then HostBase3 in
partner(client).
  Row report_window
          client real INTERCEPT, the first READY STR_INTERCEPTOR row -> SelectDestinationState, a real globe click
          on HostBase3 -> ConfirmDestinationState on HostBase3; report_set_mode 0 (Ask every time) and report_raise of
          a campaign desync (the report flow a desync runs) -> the report window on top; a real click on its ALWAYS
          SEND button (the setting changes, saved when the window closes); P0; the host dismantles HostBase3 (real
          BASES, the key of its index, the BaseView lift cell, DismantleFacilityState OK) + real GEOSCAPE; DEL_SETTLE
          watch; P1; a real click on the window's DON'T SEND; P2.
  Cells: report_window-pre (GUARD) P0: the client's stack ends SelectDestinationState, ConfirmDestinationState,
          CoopReportState; PMC holders 1, dangling 0; the window asks to send report RID with ALWAYS SEND pressed;
          the host's delete step reached (HostBase3 gone from own(host) after the DismantleFacilityState OK).
          report_window-dangle (FIX) P1 PMC dangling 0.
          report_window-closed (FIX) P1 no ConfirmDestinationState on the stack, the screen under the window
          SelectDestinationState, PMC holders 0.
          report_window-kept (GUARD) P1 the report window on top with report RID, still asking (SEND ONCE and DON'T
          SEND shown) and ALWAYS SEND pressed.
          report_window-after (FIX) P2 the window closed onto SelectDestinationState, PMC holders 0 and dangling 0,
          and options.cfg holds coopAutoReport: 1 (the setting changed before the delete is saved).
  END     CRASH (GUARD): no new crash file in the lane's crash folder since the file start; both processes alive until
          their shutdown.
Without the fix: the -dangle, -closed and -after cells FAIL (3 of 6); every other cell PASS. With the fix: all 6 PASS.
partner(gc) = geo_state bases with coopBase true (the partner's); own(gc) = coopIcon and coopBase false. Every press is
a real click_widget or inject_input except the logged test commands build_new_base, geo_set_speed, globe_point's centre
(staging: the player turns the globe), report_set_mode and report_raise (a desync report moment). One EVIDENCE line per
row, one PASS / FAIL line per cell, then the row verdict; a precondition miss ends its row (CAPTURE line, later cells
"not reached") and the file goes on; a boot miss fails report_window-pre with ONE CAPTURE line. ONE foreground run, no
skip; exit 0 only when every cell passes, else 2.
Run: python tools/coop_test/test_report_window_holders.py   (OXC_HARNESS_SLOT selects the lane)"""
import os, re, sys, time  # noqa: E401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness, session  # noqa: E401,E402
import test_removed_base_holders as rbh  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402

KEY = "49561"                               # lobby key (unused by every other test file)
RID = "5a1d0c3e8b7f2496"                    # the raised report's desync id
WINDOW = "CoopReportState"
ROWS = (("report_window", ("report_window-pre", "report_window-dangle", "report_window-closed", "report_window-kept",
                           "report_window-after")),
        ("END", ("CRASH",)))
FIX = ("report_window-dangle", "report_window-closed", "report_window-after")
q, stk, top, pmc, pmc2, wait = rbh.q, rbh.stk, rbh.top, rbh.pmc, rbh.pmc2, rbh.wait
Stop = rbh.Stop
rbh.KEY = KEY            # bring_up's lobby key
rbh.ROWS, rbh.FIX = ROWS, FIX  # Row.finish prints this file's cells


def window(gc):
    """the report window on top: its report id, whether it still asks, and the setting button pressed"""
    w = q(gc, {"cmd": "report_state"}).get("window")
    if not w:
        return None
    btns = w.get("buttons", [])
    return {"reportId": w.get("reportId"), "kind": w.get("kind"), "outcome": w.get("outcome"),
            "buttons": [b.get("text") for b in btns], "pressed": [b.get("text") for b in btns if b.get("pressed")]}


def asking(w, pressed):
    return (w is not None and w["reportId"] == RID and w["outcome"] == 0 and "SEND ONCE" in w["buttons"]
            and "DON'T SEND" in w["buttons"] and w["pressed"] == [pressed])


def cfg_mode(gc):
    try:
        with open(os.path.join(gc.user_dir, "options.cfg"), "rb") as f:
            m = re.search(rb"^\s*coopAutoReport:\s*(\d+)\s*$", f.read(), re.M)
        return int(m.group(1)) if m else None
    except OSError:
        return None


def row_report_window(b, r, st):
    h, c, ev = b.host, b.client, r.ev
    cc = rbh.census(c)
    ev["ids"], ev["boot"] = st["ids"], st.get("boot")
    hb3 = next((m for m in rbh.partner(cc) if m[1] == "HostBase3"), None)
    r.need(hb3 and cc["stack"] == ["GeoscapeState"], "report_window: client %s, HostBase3 %s" % (cc["stack"], hb3))
    rbh.globe(c, centerLon=hb3[4], centerLat=hb3[5])
    ev["zooms"] = rbh.zoom_to(c, rbh.ZOOM_MIN)
    rbh.must_click(c, "INTERCEPT", 10)
    rbh.wait_top(c, "InterceptState", 5)
    session.wait_widget_ready(c, "CANCEL")
    rows = q(c, {"cmd": "intercept_list"}).get("rows", [])
    idx = next((i for i, x in enumerate(rows) if x.get("type") == "STR_INTERCEPTOR" and x.get("status") == "STR_READY"), None)
    tl = [w for w in q(c, {"cmd": "list_widgets"}).get("widgets", []) if (w.get("type") or "").endswith("::TextList")]
    ev["rows"], ev["idx"] = [[x.get("craft"), x.get("status")] for x in rows], idx
    r.need(idx is not None and len(tl) == 1, "report_window: no READY interceptor row %s or TextLists %d" % (ev["rows"], len(tl)))
    rbh.inject(c, b.sc["client"], tl[0]["x"] + 30, tl[0]["y"] + 8 * idx + 4)
    r.need(wait(lambda: top(c) == "SelectDestinationState", 5)[0], "report_window: no SelectDestinationState after the row "
           "click: %s" % stk(c))
    ev["click"] = rbh.globe_click(c, b.sc["client"], hb3[4], hb3[5], "SelectDestinationState", pick="HostBase3")
    time.sleep(0.3)
    ev["popup"] = {"stack": stk(c), "pmc": pmc(c), "texts": rbh.texts(c)[:6]}
    r.need(ev["popup"]["stack"][-1:] == ["ConfirmDestinationState"] and "TARGET: HostBase3" in ev["popup"]["texts"],
           "report_window: no ConfirmDestinationState on HostBase3: %s %s" % (ev["popup"]["stack"], ev["popup"]["texts"]))
    ev["mode"] = q(c, {"cmd": "report_set_mode", "mode": 0})
    ev["raise"] = q(c, {"cmd": "report_raise", "kind": "world", "reportId": RID, "repaired": True})
    r.need(wait(lambda: top(c) == WINDOW, 5)[0], "report_window: no report window after report_raise: %s" % stk(c))
    session.wait_widget_ready(c, "ALWAYS SEND")
    ev["always"] = rbh.must_click(c, "ALWAYS SEND", 5)
    wait(lambda: (window(c) or {}).get("pressed") == ["ALWAYS SEND"], 5)
    p0 = ev["P0"] = {"stack": stk(c), "pmc": pmc(c), "window": window(c), "cfg": cfg_mode(c)}
    r.need(p0["stack"][-3:] == ["SelectDestinationState", "ConfirmDestinationState", WINDOW] and pmc2(p0["pmc"]) == [1, 0]
           and asking(p0["window"], "ALWAYS SEND"), "report_window P0: client %s, PMC %s, window %s (want the window over "
           "ConfirmDestinationState on HostBase3, PMC holders 1, dangling 0, asking with ALWAYS SEND pressed)"
           % (p0["stack"], pmc2(p0["pmc"]), p0["window"]))
    mark = len(rbh.logl(c))
    d = ev["dismantle"] = rbh.dismantle(h, b.sc["host"], "HostBase3")
    r.need("HostBase3" not in d["ownAfterOk"], "the host's own still holds HostBase3 after its OK: %s" % d["ownAfterOk"])
    rbh.must_click(h, "GEOSCAPE", 10)
    rbh.wait_top(h, "GeoscapeState", 15)
    ev["settle"], p1 = rbh.settle(c, rbh.DEL_SETTLE)
    p1["window"] = window(c)
    ev["P1"], ev["clientLines"] = p1, [ln for ln in rbh.lines_since(c, mark)] + rbh.hits(c, "[coop-report] window", mark)
    r.cell("report_window-pre", True, "client %s, PMC %s, window %s; the host's OK reached (own after %s)"
           % (p0["stack"][-3:], pmc2(p0["pmc"]), p0["window"], d["ownAfterOk"]))
    r.cell("report_window-dangle", p1["pmc"].get("dangling") == 0, "P1 PMC %s (want dangling 0)" % pmc2(p1["pmc"]))
    r.cell("report_window-closed", "ConfirmDestinationState" not in p1["stack"] and p1["stack"][-2:-1] == ["SelectDestinationState"]
           and p1["pmc"].get("holders") == 0, "P1 client %s, PMC holders %s (want no ConfirmDestinationState, "
           "SelectDestinationState under the window, holders 0)" % (p1["stack"], p1["pmc"].get("holders")))
    r.cell("report_window-kept", p1["stack"][-1:] == [WINDOW] and asking(p1["window"], "ALWAYS SEND"),
           "P1 top %s, window %s (want the report window, report %s, SEND ONCE and DON'T SEND, ALWAYS SEND pressed)"
           % (p1["stack"][-1:], p1["window"], RID))
    ev["dont"] = rbh.must_click(c, "DON'T SEND", 5)
    wait(lambda: top(c) != WINDOW, 5)
    time.sleep(0.3)
    p2 = ev["P2"] = {"stack": stk(c), "pmc": pmc(c), "cfg": cfg_mode(c)}
    r.cell("report_window-after", p2["stack"][-1:] == ["SelectDestinationState"] and pmc2(p2["pmc"]) == [0, 0] and p2["cfg"] == 1,
           "P2 client %s, PMC %s, options.cfg coopAutoReport %s (want top SelectDestinationState, PMC [0, 0], setting 1)"
           % (p2["stack"], pmc2(p2["pmc"]), p2["cfg"]))


def main():
    x, crash0, b, st = rbh.X(), rbh.crashes(), None, {}
    rbh.T0[0] = time.time()
    try:
        b = rbh.Boot()
        b.host = GameClient("host", None, make_user_dir("report_window_holders_host"))
        b.client = GameClient("client", None, make_user_dir("report_window_holders_client"))
        try:
            rbh.bring_up(b, st)
        except Exception as e:  # noqa: BLE001 - a boot miss fails report_window-pre with ONE CAPTURE line
            r = rbh.Row(x, b, "report_window")
            r.ev["boot"] = st.get("boot")
            r.finish("boot miss: %s: %s" % (type(e).__name__, str(e)[:300]))
        else:
            rbh.run_row(x, b, "report_window", row_report_window, st)
    finally:
        for gc in ((b.client, b.host) if b else ()):
            x.alive.append([gc.name, rbh.alive(gc)])
            try:
                if gc.proc is not None and rbh.alive(gc):
                    gc.shutdown(expected_returncodes=rbh.OKRC)
            except Exception as e:  # noqa: BLE001
                print("FAIL shutdown %s: %s" % (gc.name, str(e)[:300]), flush=True)
                x.alive[-1][1] = False
        r, new = rbh.Row(x, None, "END"), sorted(rbh.crashes() - crash0)
        r.ev.update({"newCrash": [os.path.basename(p) for p in new], "aliveUntilShutdown": x.alive, "crashDir": harness.CRASH_DIR})
        r.cell("CRASH", not new and x.alive and all(a[1] for a in x.alive),
               "new crash files %d %s; alive until shutdown %s" % (len(new), r.ev["newCrash"][:3], x.alive))
        r.finish()
    cl = [cid for _r, cs in ROWS for cid in cs]
    print("SUMMARY test_report_window_holders: %d/%d cells pass; failing %s; wall %.1f s"
          % (len(cl) - len(set(x.fails)), len(cl), sorted(set(x.fails)) or "none", rbh.now()), flush=True)
    return 0 if not x.fails else 2


if __name__ == "__main__":
    sys.exit(main())
