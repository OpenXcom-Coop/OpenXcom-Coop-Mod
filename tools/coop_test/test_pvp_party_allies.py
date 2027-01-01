"""PvP campaign with two players on each side: what two players of one side share, and what each X-COM player has alone.

The first X-COM player by seat is called the receiver, the other one the giver. Layouts:
  host_aliens  the host and seat 2 play the aliens. Every X-COM player has an own research list
  host_xcom    seats 1 and 3 play the aliens. Own research lists too
  one_list     as host_aliens, and all X-COM players share one research list: rows scripts, event and worlds only. There each
               topic is known to all, and every X-COM player reads each article

Rows and cells:
  gift       offered   the give-unit window of the giver has one button, for the receiver
             given     after the click the soldier belongs to the receiver on every machine, and only the receiver gets a window
             refused   the host refuses the order to give a soldier to an alien player, nobody's soldiers change
  templates  own       both X-COM players save a layout and a craft loadout in the same slots: each of them keeps the own
                       ones, the host stores those of another player by name, and no alien player has any
             resumed   the same after save, quit and resume
             unread    an article that an alien player reads before the save is not read for any X-COM player after the resume
  chat       side      a line on the globe reaches the ally and nobody else, from both sides
             all       with the switch to everybody it reaches everybody
  scripts    events    the month's scripts ask for topics. The one that both X-COM players have gives one event to one of
                       them, and the two that one of them has give that player an event. No event belongs to an alien player
             missions  each of the three scripts starts one mission
             topics    the story topics go to the X-COM players who fulfil their conditions, on every machine, and no alien
                       player has a research list
             articles  each X-COM player reads the articles of the own topics, once, and the aliens read none
             diary     every machine has the host's research diary, so no topic was booked twice
  event      window    an event of the giver opens its window for the giver and for nobody else
             money     its money goes to the wallet of the giver, on every machine
             topic     its topic goes to the research of the giver alone, on every machine
             no_owner  an event without an owner gives its topic to the player of the first base, on every machine
             diary     as above, after both events
  worlds     equal     every world equal to the host's, no difference seen, no repair, no save on a client's disk
Exit 0 only when every cell passes, else 1.

Run:  py -3 tools/coop_test/test_pvp_party_allies.py [layout ...]   (default: all)
"""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import pvp_party as PP  # noqa: E402
import screen_clicks as ui  # noqa: E402
import session  # noqa: E402
import test_chat_many_players as CHAT  # noqa: E402
import test_coop_peer_equip_screens as PEER  # noqa: E402
import test_month_scripts as MONTH  # noqa: E402
import test_pvp_party_resume as RES  # noqa: E402
import test_separate_equipment_templates as TMP  # noqa: E402

GAMES = 4
LAYOUTS = {"host_aliens": (0, 2), "host_xcom": (1, 3), "one_list": (0, 2)}
EVENT, EVENT_MONEY = "STR_PVP_PARTY_EVENT", 70000
EVENT_TOPIC = "STR_PVP_PARTY_TOPIC"
COMMON_EVENT, COMMON_TOPIC = "STR_PVP_PARTY_COMMON_EVENT", "STR_PVP_PARTY_COMMON_TOPIC"
RULES = f"""\
research:
  - name: {EVENT_TOPIC}
    cost: 1000
    dependencies: [{MONTH.PRE}LOCK]
  - name: {COMMON_TOPIC}
    cost: 1000
    dependencies: [{MONTH.PRE}LOCK]
events:
  - name: {COMMON_EVENT}
    description: {COMMON_EVENT}
    points: 0
    researchList: [{COMMON_TOPIC}]
  - name: {EVENT}
    description: {EVENT}
    funds: {EVENT_MONEY}
    points: 0
    researchList: [{EVENT_TOPIC}]
ufopaedia:
""" + "".join(f"""\
  - id: {MONTH.PRE}ARC_{suffix}
    type_id: 8
    section: STR_ALIEN_LIFE_FORMS
    requires: [{MONTH.PRE}ARC_{suffix}]
    text: {MONTH.PRE}ARC_{suffix}
""" for suffix in ("BOTH", "HOST", "CLIENT"))
LAYOUT_SLOT, CRAFT_SLOT = TMP.LAYOUT_SLOT, TMP.CRAFT_SLOT
ARTICLE = "STR_SKYRANGER"
WINDOW_S = 10


class Allies(PP.Rows):
    ROWS = (("gift", ("offered", "given", "refused")), ("templates", ("own", "resumed", "unread")), ("chat", ("side", "all")),
            ("scripts", ("events", "missions", "topics", "articles", "diary")), ("event", ("window", "money", "topic", "no_owner", "diary")), ("worlds", ("equal",)))

    def boot(self):
        PP.start(self.p, self.aliens)
        self.receiver, self.giver = self.xcom
        self.one_list = self.name == "one_list"
        if self.one_list:
            self.ROWS = tuple(r for r in self.ROWS if r[0] in ("scripts", "event", "worlds"))
        # topic of the mod's scripts: who has it
        self.known = {"BOTH": (self.receiver, self.giver), "HOST": (self.receiver,), "CLIENT": (self.giver,)}
        if self.one_list:
            self.known = dict.fromkeys(self.known, (self.receiver, self.giver))

    def knows(self, gc, topic):
        """The X-COM players who have this topic, as this machine holds it."""
        if self.one_list:
            known = gc.ok({"cmd": "research_probe", "names": [topic]})["researched"][topic]
            return sorted(self.p.names[s] for s in self.xcom) if known else []
        return sorted(e["name"] for e in gc.ok({"cmd": "separate_profile_state"})["players"]
                      if topic in (e.get("completedResearch") or []))

    def same_diary(self, row):
        diaries = self.by_seat(lambda gc: [(e["name"], e["date"], e["sourceName"]) for e in
                                           gc.ok({"cmd": "research_probe", "tail": 999})["diary"]["tail"]])
        self.cell(row, "diary", diaries == self.everywhere(diaries[0]),
                  f"{len(diaries[0])} entries on the host, entries by seat { {s: len(d) for s, d in diaries.items()} }, "
                  f"host {diaries[0][-8:]}")

    def owners(self):
        """{seat: {soldier: owner}} of every machine, over all bases."""
        return self.by_seat(lambda gc: {s["id"]: s["owner"] for b in gc.ok({"cmd": "get_soldiers"})["bases"]
                                        for s in b["soldiers"]})

    def opened(self, kind, cursors):
        """{seat: how many windows of this kind opened on its machine since its cursor}."""
        return {s: [t for op, t, _ in geo._read_coop_ui(self.p.seat(s), cursor)[0] if op == "push"].count(kind)
                for s, cursor in cursors.items()}

    def told(self, kind, act, seconds=WINDOW_S):
        """The seats on whose machine a window of this kind opened after act()."""
        cursors = self.by_seat(geo._log_cursor)
        act()

        def seen():
            return [s for s, n in self.opened(kind, cursors).items() if n]
        PP.wait(seen, seconds)
        time.sleep(PP.QUIET_S)
        return seen()

    # ---- rows ------------------------------------------------------------------------------------------------------

    def row_gift(self):
        p, gc = self.p, self.p.seat(self.giver)
        before = self.owners()[0]
        sid = next(n for n, owner in sorted(before.items()) if owner == self.giver)
        gc.ok({"cmd": "open_soldier_info", "base": p.bases[self.giver], "soldierId": sid})
        ui.wait_top(gc, "SoldierInfoState")
        ui.press(gc, ui.KEY_GIVE_UNIT)
        ui.wait_top(gc, "GiftSoldierMenu")
        offered = [n for n in p.names if any(n in t for t in ui.texts(gc) if p.names[self.giver] not in t)]
        self.equal("gift", "offered", offered, [p.names[self.receiver]], "who can get the soldier")
        seen = self.told("GiftNoticeState", lambda: ui.click(gc, ui.button(p.names[self.receiver])))
        want = dict(before)
        want[sid] = self.receiver
        PP.wait(lambda: all(o == want for o in self.owners().values()), PP.APPLY_S)
        now = self.owners()
        self.cell("gift", "given", all(o == want for o in now.values()) and seen == [self.receiver],
                  f"owner of soldier {sid}: { {s: o.get(sid) for s, o in now.items()} }, a window for seats {seen}")
        ui.close_to_geoscape(gc)
        self.to_globe()
        other = next(n for n, owner in sorted(want.items()) if owner == self.giver)
        index = next(i for i, b in enumerate(PP.bases(gc)) if b["name"] == p.bases[self.giver])
        fails = gc.ok({"cmd": "shared_stats"})["failCount"]
        for alien in self.aliens:
            gc.ok({"cmd": "shared_cmd", "jcmd": "soldier_gift", "baseId": index,
                   "payload": {"soldierId": other, "newOwner": alien}})
        PP.wait(lambda: gc.ok({"cmd": "shared_stats"})["failCount"] >= fails + len(self.aliens), PP.APPLY_S)
        refused = gc.ok({"cmd": "shared_stats"})["failCount"] - fails
        time.sleep(PP.QUIET_S)
        now = self.owners()
        self.cell("gift", "refused", refused == len(self.aliens) and all(o == want for o in now.values()),
                  f"{refused} of {len(self.aliens)} orders refused, owner of soldier {other}: "
                  f"{ {s: o.get(other) for s, o in now.items()} }")
        self.to_globe()

    def save_templates(self, seat):
        """One layout and one craft loadout of this player. Returns its own slots."""
        p, gc = self.p, self.p.seat(seat)
        base, mine = p.bases[seat], f"Template of seat {seat}"
        soldier = next(s["name"] for s in TMP.T.report(gc, base)["soldiers"] if s["owner"] == seat)
        PEER.open_base_inventory(gc, base)
        moved = TMP.equip(gc, soldier)
        TMP.save_layout(gc, LAYOUT_SLOT, mine, soldier, True)
        PEER.close_base_inventory(gc)
        TMP.save_craft(gc, base, CRAFT_SLOT, mine)
        slots = TMP.local_set(gc)
        assert slots["layouts"][LAYOUT_SLOT]["name"] == slots["crafts"][CRAFT_SLOT]["name"] == mine and moved, (slots, moved)
        return slots

    def templates_kept(self, name, want):
        p = self.p
        empty = {"layouts": {}, "crafts": {}}
        stored = lambda: {n: s for n, s in ((n, TMP.stored_set(p.host, n)) for n in p.names) if s != empty}  # noqa: E731
        right = {p.names[s]: w for s, w in want.items() if s}       # the host's own are in its save, not in this store
        PP.wait(lambda: stored() == right, PP.APPLY_S)
        bad = [f"seat {s} has {TMP.local_set(p.seat(s))}, want {w}" for s, w in want.items() if TMP.local_set(p.seat(s)) != w]
        bad += [] if stored() == right else [f"the host stores {stored()}, want {right}"]
        bad += [f"seat {s}, an alien player, has {TMP.local_set(p.seat(s))}" for s in self.aliens
                if TMP.local_set(p.seat(s)) != empty]
        PP.cell(f"{self.name}.templates", name, bad, f"seats {sorted(want)} have their own, the host stores {sorted(right)}")

    def row_templates(self):
        want = {s: self.save_templates(s) for s in self.xcom}
        self.templates_kept("own", want)
        reader = self.p.seat(self.aliens[0])
        reader.ok({"cmd": "open_article", "id": ARTICLE})
        reader.ok({"cmd": "inject_input", "kind": "key", "key": 27})
        self.to_globe()
        before = self.read_articles()
        RES.quit_and_resume(self.p, f"pvp_party_allies_{self.name}.sav")
        self.templates_kept("resumed", want)
        after = self.read_articles()
        self.cell("templates", "unread", after == before == self.everywhere({self.p.names[s]: {} for s in self.xcom}),
                  f"marks of the X-COM players by seat, before {before}, after {after}")

    def read_articles(self):
        """{seat: {X-COM player: {article: 0 new, 1 read, 2 hidden}}} as every machine holds it."""
        return self.by_seat(lambda gc: {e["name"]: e.get("ufopediaRuleStatus") or {}
                                        for e in gc.ok({"cmd": "separate_profile_state"})["players"]})

    def row_chat(self):
        p = self.p

        def check(name, good, lines):
            bad = []
            for text, seats, author, more in lines:
                CHAT.say(p, author, text, **more)
                try:
                    CHAT.holds(p, text, seats, author)
                except (CHAT.Bad, TimeoutError) as e:
                    bad.append(str(e)[:400])
            PP.cell(f"{self.name}.chat", name, bad, good)
        check("side", "every line is with its side only",
              [(f"from seat {s} to its side", side, s, {}) for side in (self.xcom, self.aliens) for s in side])
        check("all", "every line is with everybody",
              [(f"from seat {s} to everybody", PP.seats(p), s, {"to": "all"}) for s in PP.seats(p)])

    def row_scripts(self):
        p = self.p
        for gc in p.all:
            for suffix, seats in self.known.items():
                if self.one_list:
                    gc.ok({"cmd": "discover_research", "topic": f"{MONTH.PRE}TOPIC_{suffix}"})
                for s in seats if not self.one_list else ():
                    gc.ok({"cmd": "separate_profile_set", "player": p.names[s], "research": f"{MONTH.PRE}TOPIC_{suffix}"})
        before, cursors = MONTH.missions(p.host), self.by_seat(geo._log_cursor)
        MONTH.roll_month(*p.all)
        events, new = MONTH.events(p.host), [m for m in MONTH.missions(p.host) if m not in before]
        mine = MONTH.own(new)
        topics = {suffix: sorted(p.names[s] for s in seats) for suffix, seats in self.known.items()}
        self.evidence("scripts", events=events, missions=new)
        self.cell("scripts", "events", [kind for kind, _ in events] == sorted(self.known)
                  and all(owner in topics[kind] for kind, owner in events), f"events {events}, could go to {topics}")
        self.equal("scripts", "missions", sorted(kind for kind, _ in mine), sorted(self.known), "missions of the scripts")
        self.to_globe()

        def lists(gc):
            return {suffix: self.knows(gc, f"{MONTH.PRE}ARC_{suffix}") for suffix in self.known}
        PP.wait(lambda: all(lists(gc) == topics for gc in p.all), PP.APPLY_S)
        names = self.by_seat(lambda gc: sorted(e["name"] for e in gc.ok({"cmd": "separate_profile_state"})["players"]))
        xcom = sorted(p.names[s] for s in self.xcom)
        self.cell("scripts", "topics", self.by_seat(lists) == self.everywhere(topics) and names == self.everywhere(xcom),
                  f"who has the story topics: {self.by_seat(lists)}, players with a research list: {names}")
        self.equal("scripts", "articles", self.opened("ArticleStateText", cursors),
                   {s: sum(s in seats for seats in self.known.values()) for s in PP.seats(p)}, "articles by seat")
        self.same_diary("scripts")

    def row_event(self):
        p = self.p
        want = dict(PP.wallets(p.host))
        want[p.names[self.giver]] += EVENT_MONEY

        def runs():
            p.host.ok({"cmd": "spawn_event", "name": EVENT, "owner": p.names[self.giver]})
            self.run(lambda: session.has_state(p.seat(self.giver), "GeoscapeEventState"), 60, 2, keep=("GeoscapeEventState",))
        seen = self.told("GeoscapeEventState", runs)
        self.equal("event", "window", seen, [self.giver], "the seats with the event's window")
        self.to_globe()
        self.equal("event", "money", self.same_wallets(), self.everywhere(want), "wallets after the event")
        owners = sorted(p.names[s] for s in (self.xcom if self.one_list else [self.giver]))
        self.equal("event", "topic", self.by_seat(lambda gc: self.knows(gc, EVENT_TOPIC)), self.everywhere(owners),
                   "who has the event's topic")
        first = PP.bases(p.host)[0]["ownerPlayerName"]
        p.host.ok({"cmd": "spawn_event", "name": COMMON_EVENT})
        self.run(lambda: all(self.knows(gc, COMMON_TOPIC) for gc in p.all), 20, 2)
        self.to_globe()
        self.equal("event", "no_owner", self.by_seat(lambda gc: self.knows(gc, COMMON_TOPIC)),
                   self.everywhere(owners if self.one_list else [first]), "who has the topic of the event without an owner")
        self.same_diary("event")

    def row_worlds(self):
        p = self.p
        bad = []
        try:
            p.assert_worlds_equal(self.name)
            for gc in p.clients:
                session.assert_client_zero_disk(gc.user_dir)
        except AssertionError as e:
            bad.append(str(e)[:600])
        bad += [f"differences or repairs {p.desyncs()}"] if p.desyncs() else []
        PP.cell(f"{self.name}.worlds", "equal", bad, "every world equal to the host's, nothing repaired")


def main():
    import party
    t0, chosen = time.time(), sys.argv[1:] or list(LAYOUTS)
    with tempfile.TemporaryDirectory(prefix="oxc_pvp_allies_") as root:
        mods = [PP.make_mod(root, RULES), MONTH.MOD]
        for name, aliens in ((n, LAYOUTS[n]) for n in chosen):
            with party.Party(f"pvp_allies_{name}", players=GAMES, mods=mods,
                             options={"EnableResearchSync": name == "one_list"}) as p:
                Allies(name, p, aliens).play()
    failed = [n for n, ok in PP.RESULTS.items() if not ok]
    print(f"\n==== allies in a PvP campaign: {len(PP.RESULTS) - len(failed)}/{len(PP.RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
