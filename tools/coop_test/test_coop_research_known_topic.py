"""Regression test: completing research on an already-known topic must not crash.

Bug (player report, v2.0.6 + X-Com Files, SEPARATE co-op: "random black screen
crash a couple of days into the run"): GeoscapeState::time1Day passes
newResearch = nullptr to ResearchCompleteState when the finished topic (or its
lookup) is already researched. The SEPARATE research-sync packet in the
ResearchCompleteState constructor then read newResearch->getName() -> access
violation at address 0x18. Symbolized player dump: Json::Value::Value <-
ResearchCompleteState::ResearchCompleteState (ResearchCompleteState.cpp:103) <-
GeoscapeState::time1Day. In the dump the topic was XCF's STR_SECRET_FILES_1,
which XCF lets a player research again while it still has getOneFree rewards.

Rows (vanilla rules, no external mod). SEPARATE is one host-owned world with
private research by default: the host simulates every base and mirrors each
completion to the replica (research_done).
  A  SEPARATE: the host player re-researches a topic it already knows (the XCF
     repeatable-topic shape). Failure: the host crashes on the daily tick. The
     client replica then applies the host's completion.
  B  SEPARATE: the client player re-researches a topic it already knows. The
     host completes the client base's project (newResearch == nullptr) and the
     client replica, which owns the completion popup, applies it. Failure: either
     process crashes.
  S  SHARED: the host re-researches a known topic. The SHARED path never sends
     the SEPARATE packet (and research_done already carries "" for a null
     newResearch), so this row is green before and after the fix; it guards the
     SHARED path against the same crash.

  * PASS (exit 0): every row completes the project with both processes alive.
  * FAIL (exit 2): a game process crashed (the bug).
  * FAIL (exit 2): a precondition never held (e.g. sync never delivered the
    host's completion); the test proved nothing.
"""
import glob
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, HERE)
import harness  # noqa: E402
import session  # noqa: E402
import geo  # noqa: E402
import shared_fixture  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402

PORT = "47962"
SHARED_PORTS = (48961, 48962, 47963)
RELEASE_DIR = os.path.dirname(harness.EXE)
TOPIC_A = "STR_MOTION_SCANNER"
TOPIC_B = "STR_SECTOID_ENGINEER"  # getOneFree: 8 UFO topics; lookup STR_SECTOID
TOPIC_S = "STR_MEDI_KIT"
DAY = 26 * 60  # one daily tick plus slack, in game minutes


class Inconclusive(Exception):
    pass


def crash_logs():
    # This lane's crash folder only: every game this test starts writes its crash logs there (OXC_CRASHLOG_DIR). The
    # user dirs in TEMP also hold those of other lanes, whose tests crash on purpose, and thousands of older ones.
    return set(glob.glob(os.path.join(harness.CRASH_DIR, "**", "crash_*.log"), recursive=True))


def is_real_crash(path):
    # Every instance writes a "std::terminate called (no active exception)" log
    # on a normal quit; only a fault record marks a crash.
    with open(path, "r", errors="replace") as f:
        txt = f.read()
    return "SEH exception" in txt or "no active exception" not in txt


def research_names(gc, base=None):
    g = gc.ok({"cmd": "geo_state"})
    for b in g["bases"]:
        if (b["name"] == base) if base else (not b["coopBase"] and not b["coopIcon"]):
            return [r["name"] for r in b["research"]]
    return []


def researched(gc, topic):
    return gc.ok({"cmd": "is_researched", "topic": topic})["researched"]


def advance_day(host, client, label):
    # Speed 4 (1 hour per step), not 5: at speed 5 the host clock overwrites the
    # SEPARATE client's mid-step, so the client's own daily tick can be skipped or
    # doubled and row B's client-side completion would depend on timing.
    r = geo.skip_ingame_time(host, client, minutes=DAY, speed_idx=4,
                             real_timeout=90, stuck_timeout=40)
    print(f"[{label}] advanced {r['game_minutes']} min, dismissed={r['dismissed']}")


def separate_rows(host, client):
    # Row A: the host completes a topic it already knows -> newResearch == nullptr.
    geo.slow_clock(host, client)
    for gc in (host, client):  # keep both replicas of the one world equal
        gc.ok({"cmd": "separate_profile_set", "player": "HostPlayer", "research": TOPIC_A})
        gc.ok({"cmd": "start_research", "base": "HostBase", "topic": TOPIC_A,
               "cost": 1, "scientists": 1})
    if not researched(host, TOPIC_A):
        raise Inconclusive(f"row A: the host player does not know {TOPIC_A}")
    advance_day(host, client, "A")
    if TOPIC_A in research_names(host):
        raise Inconclusive(f"row A: host project {TOPIC_A} never completed")
    # The replica also started nothing; it must show the host base's finished state.
    client.wait_for("row A: client replica applied the host's completion",
                    lambda: (TOPIC_A not in research_names(client, "HostBase")) or None,
                    timeout=30, interval=0.5)
    print(f"PASS row A: host re-researched known {TOPIC_A}, the replica applied it")

    # Row B: the client player already knows TOPIC_B; the host runs that player's
    # project at ClientBase and mirrors the completion to the client.
    geo.slow_clock(host, client)
    for gc in (host, client):  # keep both replicas of the one world equal
        gc.ok({"cmd": "separate_profile_set", "player": "ClientPlayer", "research": TOPIC_B})
        gc.ok({"cmd": "start_research", "base": "ClientBase", "topic": TOPIC_B,
               "cost": 1, "scientists": 1})
    if not researched(client, TOPIC_B):
        raise Inconclusive(f"row B: the client player does not know {TOPIC_B}")
    advance_day(host, client, "B")
    if TOPIC_B in research_names(host, "ClientBase"):
        raise Inconclusive(f"row B: host never completed the client base's {TOPIC_B}")
    client.wait_for("row B: client replica applied the completion",
                    lambda: (TOPIC_B not in research_names(client, "ClientBase")) or None,
                    timeout=30, interval=0.5)
    print(f"PASS row B: client player's known {TOPIC_B} completed on both machines")


def shared_row(out):
    js = shared_fixture.bring_up("rkts", SHARED_PORTS)
    host, client = js.host, js.client
    try:
        geo.slow_clock(host, client)
        for gc in (host, client):  # keep the shared world identical
            gc.ok({"cmd": "discover_research", "topic": TOPIC_S})
            gc.ok({"cmd": "start_research", "topic": TOPIC_S, "cost": 1, "scientists": 1})
        advance_day(host, client, "S")
        if TOPIC_S in research_names(host):
            raise Inconclusive(f"row S: host project {TOPIC_S} never completed")
        client.wait_for("row S: replica applied research_done",
                        lambda: (TOPIC_S not in research_names(client)) or None,
                        timeout=30, interval=0.5)
        print(f"PASS row S: SHARED host re-researched known {TOPIC_S}")
    finally:
        time.sleep(1.5)
        out["rc"] = (host.proc.poll(), client.proc.poll())
        js.shutdown()


def main():
    assert os.path.isfile(harness.EXE), "no exe (set OXC_TEST_EXE): " + harness.EXE
    pre = crash_logs()
    host = GameClient("host", 48963, make_user_dir("rkt_host"))
    client = GameClient("client", 48964, make_user_dir("rkt_client"))
    host.spawn(); client.spawn()
    host.connect(); client.connect()
    note = None
    inconclusive = None
    try:
        session.new_campaign(host, client, port=PORT)
        geo.wait_both_ready(host, client)
        separate_rows(host, client)
    except Inconclusive as e:
        inconclusive = str(e)
    except Exception as e:  # a dropped socket mid-command == a crash
        note = f"{type(e).__name__}: {e}"
    finally:
        time.sleep(1.5)
        sep_rc = (host.proc.poll(), client.proc.poll())
        for gc in (host, client):
            try:
                gc.shutdown()
            except Exception:
                pass

    shared = {"rc": (None, None)}
    if note is None and inconclusive is None and sep_rc == (None, None):
        try:
            shared_row(shared)
        except Inconclusive as e:
            inconclusive = str(e)
        except Exception as e:
            note = f"{type(e).__name__}: {e}"

    new_logs = sorted(p for p in crash_logs() - pre if is_real_crash(p))
    crashed = bool(new_logs) or sep_rc != (None, None) or shared["rc"] != (None, None)
    print("==== RESULT ====")
    print("separate rc (host, client):", sep_rc, "| shared rc:", shared["rc"],
          "| new crash logs:", [os.path.basename(x) for x in new_logs],
          "| note:", note, "| inconclusive:", inconclusive)
    for p in new_logs:
        with open(p, "r", errors="replace") as f:
            sys.stdout.write(f.read())

    if crashed:
        print("FAIL: completing research on an already-known topic crashed the game")
        sys.exit(2)
    if inconclusive or note:
        print("INCONCLUSIVE:", inconclusive or note)
        sys.exit(2)  # a precondition miss fails the run
    print("PASS: research on an already-known topic completes without a crash (SEPARATE + SHARED)")
    sys.exit(0)


if __name__ == "__main__":
    main()
