"""test_player_report_textarea.py: the text box of the bug report and feature request form (CoopTextArea), on the
test-only screen textarea_open pushes: one multi-line box (4000 code points, focused first) and one one-line box
(100 code points); Tab moves the keyboard between them and nothing on that screen handles Escape. Every key and
click is a real SDL event (inject_input). textarea_state reads each box: text, caret, first visible line, display
lines (start and text), focus, rects, scroll, the marks for text above and below, the font's character widths, and
the key repeat setting. The test checks the wrap, the caret moves and the scrolling against its own model of the
rules, built from those character widths:
  wrap   a character that would pass the text area's right edge moves its word to the next line (break after the
         last space of the line), or, with no space to break at, starts the next line itself; spaces stay at the end
         of the line they follow; a line break always starts a line
  caret  a display line's positions run from its start to the position before the space or line break it ends with
         (the last line: to the end of the text); Up, Down, Page Up and Page Down go to the position whose x is
         nearest the column the run of vertical moves started from (the first of two equally near); Home and End go
         to the ends of the display line; a click goes to the position nearest the click on the clicked line
  view   the first visible line follows the caret (whole lines); Page Up and Page Down first move the view a page;
         the wheel scrolls 3 lines and leaves the caret; a one-line box scrolls sideways
Two boots:
  A  user dir player_report_textarea, the main menu: rows TYPE, WRAP, CARET, SCROLL, LIMIT, EDIT, CLICK, TAB, ESC, LINE
  B  a co-op skirmish (test_client_gates.bring_up: the client owns one soldier), user dirs player_report_textarea_host
     and _client: row COOP on the client, with the battle under the text box screen
Rows and cells:
  TYPE    TYPE-readback   typed text with two line breaks (Enter and keypad Enter) and accented letters reads back
                          exactly, caret at the end
  WRAP    WRAP-lines      a long paragraph with a word longer than the box: the display lines are the model's, at
                          least 4, one of them a break inside the long word, and every line's ink fits the text area
  CARET   CARET-keys      Home, End, Left, Right, Up, Down, Page Up and Page Down across wrapped lines and a short
                          line each put the caret where the model says; the path crosses a wrapped line boundary and
                          passes the short line where the remembered column matters
  SCROLL  SCROLL-overflow typing past the last visible line scrolls one line; the caret stays in view; mark above only
          SCROLL-pages    Page Up and Page Down on 30 lines move caret and view as the model says
          SCROLL-wheel    two wheel steps up scroll 6 lines and leave the caret; mark below
          SCROLL-follow   a typed character brings the caret's line back into view
  LIMIT   LIMIT-multi     3985 code points preloaded by the hook; of 20 typed characters the first 15 go in (4000),
                          and Enter at the limit adds nothing
          LIMIT-line      the one-line box: 95 preloaded, 10 typed, the first 5 go in (100)
  EDIT    EDIT-backspace  Backspace removes the character before the caret, joins two lines, does nothing at the start
          EDIT-delete     Delete removes the line break after the caret, does nothing at the end
  CLICK   CLICK-multi     with the one-line box focused, a click on the multi-line box's second display line puts the
                          caret at the clicked position and moves the keyboard there
          CLICK-line      a click in the one-line box puts its caret at the clicked position and moves the keyboard
  TAB     TAB-focus       Tab moves the keyboard to the other box and back; exactly one box has it; no tab character
          TAB-repeat      key repeat is on while a box has the keyboard and back to its earlier setting once the
                          screen is closed
  ESC     ESC-kept        Escape changes neither box's text, caret or focus, and the screen stays
  LINE    LINE-enter      Enter and keypad Enter add nothing to the one-line box
          LINE-scroll     70 typed characters scroll the one-line box sideways with the caret in view; Home scrolls
                          back to 0
  COOP    COOP-chat       on the client, with the box focused, typing "yes" (the chat key is Y) lands in the box and
                          the chat stays closed
          COOP-gift       keypad 2 with Num Lock types "2" and opens no gift screen
          COOP-notes      Ctrl+N opens no notes screen and types nothing
          COOP-controls   with the text box screen closed, the same three keys open the chat, the gift screen and the
                          notes screen (so the three cells above are not true by construction)
  no_crash  no new crash_* file and every boot exited 0
A boot that does not reach its first screen fails every cell of its rows with ONE CAPTURE line. Polls 0.05 s, waits
bounded. ONE EVIDENCE line per row, one PASS/FAIL line per cell. One run, in the foreground, no skip path; exit 0 iff
every cell passes, else 2.
"""
import bisect
import os
import sys
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import test_client_gates as tcg  # noqa: E402
import test_crash_reporter as tcr  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402

POLL, W_BOOT, W_STEP, W_QUIET, W_OPEN = 0.05, 60.0, 5.0, 0.5, 10.0
COOP_KEY = "47931"
MULTI_MAX, LINE_MAX, WHEEL_LINES = 4000, 100, 3
K_BACKSPACE, K_TAB, K_RETURN, K_ESCAPE, K_DELETE = 8, 9, 13, 27, 127
K_KP2, K_KP_ENTER = 258, 271
K_UP, K_DOWN, K_RIGHT, K_LEFT, K_HOME, K_END, K_PAGEUP, K_PAGEDOWN = 273, 274, 275, 276, 278, 279, 280, 281
K_N, K_Y = 110, 121
TYPE_TEXT = "Hello world\nSecond line ends here\rThird: d\u00e9j\u00e0 vu"     # \r = keypad Enter
WRAP_TEXT = ("The radar showed two bases after the reload and the second one had no hangar at all. " * 2
             + "Supercalifragilisticexpialidociousandthenquitealotmorelettersandnospaceatallforawhile end")
CARET_TEXT = ("Alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima\nmike\n"
              "november oscar papa quebec romeo sierra tango uniform victor whiskey xray")
q, js, short = tcr.q, tcr.js, tcr.short


class Stop(Exception):
    """a step's wait timed out or a hook failed: the row ends here"""


def wait_for(what, pred, timeout=W_STEP):
    t0 = time.time()
    while time.time() - t0 < timeout:
        got = pred()
        if got:
            return got
        time.sleep(POLL)
    raise Stop("%s not within %.0f s" % (what, timeout))


def wait_quiet(pred, timeout=W_STEP):
    try:
        return wait_for("effect", pred, timeout)
    except Stop:
        return False


def must(g, obj):
    r = q(g, obj)
    if r.get("ok") is not True:
        raise Stop("%s: %s" % (obj.get("cmd"), js(r)[:300]))
    return r


def key(g, sym, uni=0, mod=None):
    o = {"cmd": "inject_input", "kind": "key", "key": sym, "unicode": uni}
    if mod:
        o["mod"] = mod
    must(g, o)


def type_text(g, s):
    """one key per character: a line break is Enter, a carriage return keypad Enter, a capital the letter's key"""
    for ch in s:
        if ch == "\n":
            key(g, K_RETURN, 13)
        elif ch == "\r":
            key(g, K_KP_ENTER, 13)
        else:
            o = ord(ch)
            key(g, ord(ch.lower()) if o < 128 else 0, o)


def ts(g):
    return q(g, {"cmd": "textarea_state"})


def box(g, name):
    return (ts(g).get("boxes") or {}).get(name) or {}


def close_screen(g):
    if ts(g).get("open"):
        q(g, {"cmd": "textarea_close"})
        wait_for("the text box screen gone", lambda: not ts(g).get("open"))


def open_screen(g):
    """close a screen a failed row left, open a fresh one, wait until it is on top with the multi-line box focused"""
    close_screen(g)
    must(g, {"cmd": "textarea_open"})

    def ready():
        s = ts(g)
        return s if s.get("top") and ((s.get("boxes") or {}).get("multi") or {}).get("focused") else None
    return wait_for("the text box screen on top", ready, W_OPEN)


def set_box(g, name, text, caret=None):
    o = {"cmd": "textarea_set", "box": name, "text": text}
    if caret is not None:
        o["caret"] = caret
    must(g, o)
    return wait_for("%s text set" % name, lambda: (lambda b: b if b.get("text") == text else None)(box(g, name)))


def expect(g, name, **want):
    """poll until every field in want matches the box -> the box; Stop with what was seen otherwise"""
    seen = {}

    def ok():
        b = box(g, name)
        seen.update({k: b.get(k) for k in want})
        return b if all(b.get(k) == v for k, v in want.items()) else None
    try:
        return wait_for("%s %s" % (name, want), ok)
    except Stop:
        raise Stop("%s: want %s, seen %s" % (name, js(want)[:300], js(seen)[:300]))


def quiet(g, name):
    """W_QUIET s after keys that should change nothing -> the box"""
    time.sleep(W_QUIET)
    return box(g, name)


def click(g, s, lx, ly, button="left"):
    """a click at a logical (320x200) point, sent in window pixels"""
    sc = s["screen"]
    must(g, {"cmd": "inject_input", "kind": "click", "button": button,
             "x": int(lx * sc["xScale"] + sc["left"]), "y": int(ly * sc["yScale"] + sc["top"])})


# ---- the model --------------------------------------------------------------------------------------------------

class Model:
    """a box's display lines, caret positions and x from its text and the font's character widths"""

    def __init__(self, s, name):
        b = s["boxes"][name]
        self.text, self.widths = b["text"], s["charWidths"]
        self.starts = [ln["start"] for ln in b["lines"]]
        self.visible = b["visibleLines"]

    def w(self, ch):
        return self.widths.get(ch, 0)

    def line_of(self, pos):
        return bisect.bisect_right(self.starts, pos) - 1

    def line_end(self, line):
        return self.starts[line + 1] - 1 if line + 1 < len(self.starts) else len(self.text)

    def x_of(self, pos):
        return sum(self.w(self.text[i]) for i in range(self.starts[self.line_of(pos)], pos))

    def nearest(self, line, x):
        best, bd, px = self.starts[line], abs(x), 0
        for p in range(self.starts[line], self.line_end(line)):
            px += self.w(self.text[p])
            if abs(px - x) < bd:
                best, bd = p + 1, abs(px - x)
        return best


def wrap_starts(text, widths, avail):
    """the wrap rule, written from the rule (not from the game's code) -> the display lines' starts"""
    starts, line_start, brk, width = [0], 0, None, 0
    for i, ch in enumerate(text):
        if ch == "\n":
            starts.append(i + 1)
            line_start, brk, width = i + 1, None, 0
            continue
        cw = widths.get(ch, 0)
        if ch == " ":
            width, brk = width + cw, i + 1
            continue
        while width + cw > avail and i > line_start:
            nxt = brk if (brk is not None and line_start < brk <= i) else i
            starts.append(nxt)
            line_start, brk = nxt, None
            width = sum(widths.get(text[j], 0) for j in range(nxt, i))
        width += cw
    return starts


def ink_width(text, widths):
    return sum(widths.get(ch, 0) for ch in text.rstrip(" \n"))


def caret_line(b):
    line = bisect.bisect_right([ln["start"] for ln in b["lines"]], b["caret"]) - 1
    return b["firstLine"] <= line < b["firstLine"] + b["visibleLines"], line


# ---- rows -------------------------------------------------------------------------------------------------------

class Row:
    def __init__(self, rid, cells):
        self.rid, self.cells, self.res, self.ev, self.t0 = rid, cells, {}, {}, time.time()

    def cell(self, cid, label, ok, seen=None):
        if cid not in self.res:
            self.res[cid] = (bool(ok), label if ok else "%s (seen: %s)" % (label, js(seen)[:900]))

    def end(self, results, err=None):
        for c in self.cells:
            if c not in self.res:
                self.res[c] = (False, err or "not judged")
        self.ev["wall s"] = round(time.time() - self.t0, 1)
        print("EVIDENCE %s: %s" % (self.rid, js(self.ev)[:3000]), flush=True)
        for c in self.cells:
            ok, label = self.res[c]
            print("%s %s: %s" % ("PASS" if ok else "FAIL", c, label), flush=True)
            results[c] = ok
        fails = [c for c in self.cells if not self.res[c][0]]
        print(("PASS %s" % self.rid) if not fails else ("FAIL %s: %s" % (self.rid, " ".join(fails))), flush=True)


def run_row(fn, g, results):
    try:
        fn(g, results)
    except Exception as e:  # a row that raised outside its own Stop
        print("FAIL %s: harness error %s" % (getattr(fn, "__name__", "row"), short(e, 300)), flush=True)


def row_type(g, results):
    r = Row("TYPE", ["TYPE-readback"])
    try:
        open_screen(g)
        type_text(g, TYPE_TEXT)
        want = TYPE_TEXT.replace("\r", "\n")
        b = expect(g, "multi", text=want, caret=len(want))
        r.ev.update(text=b["text"], caret=b["caret"], lines=[ln["text"] for ln in b["lines"]])
        r.cell("TYPE-readback", "typed text with Enter, keypad Enter and accented letters reads back exactly, caret at "
               "the end, 3 lines", b["lineCount"] == 3, b)
        r.end(results)
    except Stop as e:
        r.end(results, "stopped: %s" % e)


def row_wrap(g, results):
    r = Row("WRAP", ["WRAP-lines"])
    try:
        open_screen(g)
        set_box(g, "multi", WRAP_TEXT)
        s = ts(g)
        b, widths = s["boxes"]["multi"], s["charWidths"]
        avail = b["textRect"]["w"]
        want = wrap_starts(WRAP_TEXT, widths, avail)
        got = [ln["start"] for ln in b["lines"]]
        texts = [ln["text"] for ln in b["lines"]]
        inks = [ink_width(t, widths) for t in texts]
        inside = [i for i in range(1, len(got)) if WRAP_TEXT[got[i] - 1] not in " \n"]
        r.ev.update(avail=avail, boxW=b["rect"]["w"], starts=got, model=want, inks=inks, wordBreaks=inside)
        r.cell("WRAP-lines", "display lines = the model's wrap at the text area width (at least 4, one break inside the "
               "long word), every line's ink within the area, the lines join to the text",
               got == want and len(got) >= 4 and len(inside) >= 1 and max(inks) <= avail
               and "".join(texts) == WRAP_TEXT and avail >= b["rect"]["w"] - 12, {"got": got, "want": want})
        r.end(results)
    except Stop as e:
        r.end(results, "stopped: %s" % e)


def row_caret(g, results):
    r = Row("CARET", ["CARET-keys"])
    try:
        open_screen(g)
        set_box(g, "multi", CARET_TEXT)
        m = Model(ts(g), "multi")
        keys = ([("HOME", K_HOME)] + [("RIGHT", K_RIGHT)] * 12 + [("UP", K_UP)] * 4 + [("DOWN", K_DOWN)] * 4
                + [("END", K_END), ("LEFT", K_LEFT), ("LEFT", K_LEFT), ("PAGEUP", K_PAGEUP), ("PAGEDOWN", K_PAGEDOWN),
                   ("HOME", K_HOME), ("END", K_END)])
        caret, goal, steps, bad = len(m.text), None, [], []
        crossed_wrap = sticky_matters = False
        for name, sym in keys:
            line = m.line_of(caret)
            if name in ("UP", "DOWN", "PAGEUP", "PAGEDOWN"):
                goal = m.x_of(caret) if goal is None else goal
                delta = {"UP": -1, "DOWN": 1, "PAGEUP": -m.visible, "PAGEDOWN": m.visible}[name]
                target = max(0, min(line + delta, len(m.starts) - 1))
                if target != line:
                    plain = m.nearest(target, m.x_of(caret))
                    caret = m.nearest(target, goal)
                    sticky_matters = sticky_matters or plain != caret
                    if abs(target - line) == 1 and m.text[m.starts[max(line, target)] - 1] != "\n":
                        crossed_wrap = True
            else:
                goal = None
                caret = {"HOME": m.starts[line], "END": m.line_end(line), "LEFT": max(0, caret - 1),
                         "RIGHT": min(len(m.text), caret + 1)}[name]
            key(g, sym)
            try:
                got = expect(g, "multi", caret=caret)["caret"]
            except Stop:
                got = box(g, "multi").get("caret")
                bad.append([name, caret, got])
            steps.append([name, caret, got])
        r.ev.update(starts=m.starts, steps=steps, crossedWrap=crossed_wrap, stickyMatters=sticky_matters)
        r.cell("CARET-keys", "every caret key lands where the model says (%d keys), across a wrapped line boundary and "
               "past the short line with the remembered column" % len(keys),
               not bad and crossed_wrap and sticky_matters and len(m.starts) >= 5, {"bad": bad, "starts": m.starts})
        r.end(results)
    except Stop as e:
        r.end(results, "stopped: %s" % e)


def row_scroll(g, results):
    r = Row("SCROLL", ["SCROLL-overflow", "SCROLL-pages", "SCROLL-wheel", "SCROLL-follow"])
    try:
        s = open_screen(g)
        v = s["boxes"]["multi"]["visibleLines"]
        full = "\n".join("line %02d" % i for i in range(1, v + 1))
        b0 = set_box(g, "multi", full)
        type_text(g, "\nline %02d" % (v + 1))
        want = full + "\nline %02d" % (v + 1)
        b = expect(g, "multi", text=want)
        vis, line = caret_line(b)
        r.ev["overflow"] = {"visible": v, "before": [b0["firstLine"], b0["markAbove"], b0["markBelow"]],
                            "after": [b["firstLine"], b["lineCount"], line, b["markAbove"], b["markBelow"]]}
        r.cell("SCROLL-overflow", "with %d lines in view, typing line %d scrolls one line (first line 1), the caret's "
               "line in view, mark above only" % (v, v + 1),
               b0["firstLine"] == 0 and not b0["markAbove"] and b["lineCount"] == v + 1 and b["firstLine"] == 1 and vis
               and b["markAbove"] and not b["markBelow"], r.ev["overflow"])

        thirty = "\n".join("row %02d of the long list" % i for i in range(1, 31))
        b = set_box(g, "multi", thirty)
        first, caret = b["firstLine"], b["caret"]
        m = Model(ts(g), "multi")
        pages = [["start", first, caret]]
        model_ok, goal = first == 30 - v, None
        for name, sym, d in (("PAGEUP", K_PAGEUP, -1), ("PAGEUP", K_PAGEUP, -1), ("PAGEDOWN", K_PAGEDOWN, 1)):
            goal = m.x_of(caret) if goal is None else goal
            line = m.line_of(caret)
            first = max(0, first - v) if d < 0 else min(first + v, max(0, 30 - v))
            target = max(0, min(line + d * v, 29))
            caret = m.nearest(target, goal) if target != line else caret
            if target < first:
                first = target
            elif target >= first + v:
                first = target - v + 1
            key(g, sym)
            try:
                b = expect(g, "multi", caret=caret, firstLine=first)
            except Stop:
                b = box(g, "multi")
                model_ok = False
            pages.append([name, first, caret, b.get("firstLine"), b.get("caret")])
        r.ev["pages"] = pages
        r.cell("SCROLL-pages", "on 30 lines, Page Up twice and Page Down once move caret and view as the model says",
               model_ok, pages)

        key(g, K_END)
        b = expect(g, "multi", caret=m.line_end(m.line_of(caret)))
        f0, c0 = b["firstLine"], b["caret"]
        rect = b["rect"]
        for _ in range(2):
            click(g, ts(g), rect["x"] + rect["w"] / 2.0, rect["y"] + rect["h"] / 2.0, "wheelup")
        want_first = max(0, f0 - 2 * WHEEL_LINES)
        try:
            b = expect(g, "multi", firstLine=want_first, caret=c0)
        except Stop:
            b = box(g, "multi")
        vis_w, line_w = caret_line(b)
        r.ev["wheel"] = {"before": [f0, c0], "after": [b.get("firstLine"), b.get("caret"), b.get("markBelow")],
                         "caretLine": line_w}
        r.cell("SCROLL-wheel", "two wheel steps up scroll %d lines (first line %d -> %d), the caret stays at %d, mark "
               "below" % (2 * WHEEL_LINES, f0, want_first, c0),
               f0 >= 2 * WHEEL_LINES and b.get("firstLine") == want_first and b.get("caret") == c0
               and b.get("markBelow") is True, r.ev["wheel"])

        type_text(g, "x")
        b = expect(g, "multi", caret=c0 + 1)
        vis_f, line_f = caret_line(b)
        model = line_f - v + 1 if line_f >= want_first + v else (line_f if line_f < want_first else want_first)
        r.ev["follow"] = {"caretLine": line_f, "firstLine": b["firstLine"], "model": model, "hiddenBefore": not vis_w}
        r.cell("SCROLL-follow", "a typed character brings the caret's line back into view (first line as the model says)",
               not vis_w and vis_f and b["firstLine"] == model, r.ev["follow"])
        r.end(results)
    except Stop as e:
        r.end(results, "stopped: %s" % e)


def row_limit(g, results):
    r = Row("LIMIT", ["LIMIT-multi", "LIMIT-line"])
    try:
        open_screen(g)
        pre = ("abcdefghi " * 400)[:MULTI_MAX - 15]
        set_box(g, "multi", pre)
        typed = "0123456789ABCDEFGHIJ"
        type_text(g, typed)
        want = pre + typed[:15]
        b = expect(g, "multi", length=MULTI_MAX, caret=MULTI_MAX)
        key(g, K_RETURN, 13)
        b2 = quiet(g, "multi")
        r.ev["multi"] = {"preload": len(pre), "length": b2.get("length"), "tail": (b2.get("text") or "")[-20:],
                         "maxLength": b2.get("maxLength")}
        r.cell("LIMIT-multi", "3985 preloaded + 20 typed: the first 15 go in (4000 code points, caret 4000), Enter at "
               "the limit adds nothing", b["text"] == want and b2.get("text") == want and b2.get("caret") == MULTI_MAX
               and b2.get("maxLength") == MULTI_MAX, r.ev["multi"])

        key(g, K_TAB, 9)
        expect(g, "line", focused=True)
        pre_l = "c" * (LINE_MAX - 5)
        set_box(g, "line", pre_l)
        type_text(g, "0123456789")
        want_l = pre_l + "01234"
        expect(g, "line", length=LINE_MAX)
        b = quiet(g, "line")
        r.ev["line"] = {"length": b.get("length"), "tail": (b.get("text") or "")[-10:], "maxLength": b.get("maxLength")}
        r.cell("LIMIT-line", "one-line box: 95 preloaded + 10 typed, the first 5 go in (100)",
               b.get("text") == want_l and b.get("caret") == LINE_MAX and b.get("maxLength") == LINE_MAX, r.ev["line"])
        r.end(results)
    except Stop as e:
        r.end(results, "stopped: %s" % e)


def row_edit(g, results):
    r = Row("EDIT", ["EDIT-backspace", "EDIT-delete"])
    try:
        open_screen(g)
        set_box(g, "multi", "abcdef\nghi")
        steps, bs_ok, del_ok = [], True, True
        keys = [("BACKSPACE", K_BACKSPACE, "abcdef\ngh", 9, "bs"), ("LEFT", K_LEFT, None, 8, None),
                ("LEFT", K_LEFT, None, 7, None), ("LEFT", K_LEFT, None, 6, None),
                ("DELETE", K_DELETE, "abcdefgh", 6, "del"), ("BACKSPACE", K_BACKSPACE, "abcdegh", 5, "bs"),
                ("HOME", K_HOME, None, 0, None), ("BACKSPACE", K_BACKSPACE, "abcdegh", 0, "bs-noop"),
                ("END", K_END, None, 7, None), ("DELETE", K_DELETE, "abcdegh", 7, "del-noop")]
        text = "abcdef\nghi"
        for name, sym, want_text, want_caret, kind in keys:
            text = want_text or text
            key(g, sym)
            try:
                expect(g, "multi", text=text, caret=want_caret)
                if kind and kind.endswith("-noop"):
                    b = quiet(g, "multi")
                    if b.get("text") != text or b.get("caret") != want_caret:
                        raise Stop("changed later: %s" % js([b.get("text"), b.get("caret")]))
                steps.append([name, text, want_caret, "ok"])
            except Stop as e:
                steps.append([name, text, want_caret, str(e)[:200]])
                if kind and kind.startswith("bs"):
                    bs_ok = False
                elif kind and kind.startswith("del"):
                    del_ok = False
                else:
                    bs_ok = del_ok = False
        lines = box(g, "multi").get("lineCount")
        r.ev.update(steps=steps, lineCountAfterJoin=lines)
        r.cell("EDIT-backspace", "Backspace removes the character before the caret, and at the start does nothing",
               bs_ok, steps)
        r.cell("EDIT-delete", "Delete removes the line break after the caret (one line left), and at the end does nothing",
               del_ok and lines == 1, steps)
        r.end(results)
    except Stop as e:
        r.end(results, "stopped: %s" % e)


def row_click(g, results):
    r = Row("CLICK", ["CLICK-multi", "CLICK-line"])
    try:
        open_screen(g)
        set_box(g, "multi", CARET_TEXT, caret=0)
        set_box(g, "line", "someone@example.org", caret=0)
        key(g, K_TAB, 9)
        expect(g, "line", focused=True)
        s = ts(g)
        m, b = Model(s, "multi"), s["boxes"]["multi"]
        p = m.starts[1] + 7
        tr, lh = b["textRect"], b["lineHeight"]
        lx, ly = tr["x"] + m.x_of(p) + 0.5, tr["y"] + (1 - b["firstLine"]) * lh + lh / 2.0
        click(g, s, lx, ly)
        try:
            b = expect(g, "multi", caret=p, focused=True)
        except Stop:
            b = box(g, "multi")
        line_focus = box(g, "line").get("focused")
        r.ev["multi"] = {"target": p, "at": [lx, ly], "caret": b.get("caret"), "focused": b.get("focused"),
                         "lineFocused": line_focus}
        r.cell("CLICK-multi", "a click on display line 2 of the multi-line box puts the caret at %d and moves the "
               "keyboard there from the one-line box" % p,
               b.get("caret") == p and b.get("focused") is True and line_focus is False, r.ev["multi"])

        s = ts(g)
        ml, bl = Model(s, "line"), s["boxes"]["line"]
        p = 4
        tr = bl["textRect"]
        lx, ly = tr["x"] + ml.x_of(p) - bl["scrollX"] + 0.5, tr["y"] + bl["lineHeight"] / 2.0
        click(g, s, lx, ly)
        try:
            bl = expect(g, "line", caret=p, focused=True)
        except Stop:
            bl = box(g, "line")
        multi_focus = box(g, "multi").get("focused")
        r.ev["line"] = {"target": p, "at": [lx, ly], "caret": bl.get("caret"), "focused": bl.get("focused"),
                        "multiFocused": multi_focus}
        r.cell("CLICK-line", "a click in the one-line box puts its caret at 4 and moves the keyboard there",
               bl.get("caret") == p and bl.get("focused") is True and multi_focus is False, r.ev["line"])
        r.end(results)
    except Stop as e:
        r.end(results, "stopped: %s" % e)


def row_tab(g, results):
    r = Row("TAB", ["TAB-focus", "TAB-repeat"])
    try:
        close_screen(g)
        before = ts(g).get("keyRepeat")
        s = open_screen(g)
        during = s.get("keyRepeat")
        set_box(g, "multi", "first")
        set_box(g, "line", "second")
        seq = []
        for want in ("line", "multi", "line"):
            key(g, K_TAB, 9)
            wait_quiet(lambda: (lambda bx: bx if (bx.get(want) or {}).get("focused") else None)(ts(g).get("boxes") or {}))
            st = ts(g)["boxes"]
            seq.append([want, st["multi"]["focused"], st["line"]["focused"], st["multi"]["text"], st["line"]["text"]])
        good = all(row[1] == (row[0] == "multi") and row[2] == (row[0] == "line") and row[3] == "first"
                   and row[4] == "second" for row in seq)
        r.ev.update(seq=seq)
        r.cell("TAB-focus", "Tab moves the keyboard line -> multi -> line, exactly one box has it, no tab character "
               "typed", good, seq)
        close_screen(g)
        after = ts(g).get("keyRepeat")
        r.ev["keyRepeat"] = {"before": before, "during": during, "after": after}
        r.cell("TAB-repeat", "key repeat on while a box has the keyboard, back to the earlier setting after the "
               "screen closes", before is not None and bool(during) and during.get("delay", 0) > 0
               and after == before and before.get("delay") == 0, r.ev["keyRepeat"])
        r.end(results)
    except Stop as e:
        r.end(results, "stopped: %s" % e)


def row_esc(g, results):
    r = Row("ESC", ["ESC-kept"])
    try:
        open_screen(g)
        set_box(g, "multi", "Keep this text", caret=5)
        key(g, K_ESCAPE, 27)
        bm = quiet(g, "multi")
        top_m = ts(g).get("top")
        key(g, K_TAB, 9)
        expect(g, "line", focused=True)
        set_box(g, "line", "contact", caret=3)
        key(g, K_ESCAPE, 27)
        bl = quiet(g, "line")
        top_l = ts(g).get("top")
        r.ev.update(multi=[bm.get("text"), bm.get("caret"), bm.get("focused"), top_m],
                    line=[bl.get("text"), bl.get("caret"), bl.get("focused"), top_l])
        r.cell("ESC-kept", "Escape changes neither box's text, caret or focus, and the screen stays on top",
               bm.get("text") == "Keep this text" and bm.get("caret") == 5 and bm.get("focused") is True and top_m
               and bl.get("text") == "contact" and bl.get("caret") == 3 and bl.get("focused") is True and top_l,
               r.ev)
        r.end(results)
    except Stop as e:
        r.end(results, "stopped: %s" % e)


def row_line(g, results):
    r = Row("LINE", ["LINE-enter", "LINE-scroll"])
    try:
        open_screen(g)
        key(g, K_TAB, 9)
        expect(g, "line", focused=True)
        set_box(g, "line", "name")
        key(g, K_RETURN, 13)
        key(g, K_KP_ENTER, 13)
        b = quiet(g, "line")
        r.ev["enter"] = [b.get("text"), b.get("caret"), b.get("lineCount")]
        r.cell("LINE-enter", "Enter and keypad Enter add nothing to the one-line box",
               b.get("text") == "name" and b.get("caret") == 4 and b.get("lineCount") == 1, r.ev["enter"])

        long_text = "".join(chr(ord("a") + i % 26) for i in range(70))
        type_text(g, long_text)
        b = expect(g, "line", text="name" + long_text)
        m = Model(ts(g), "line")
        cx = m.x_of(b["caret"]) - b["scrollX"]
        key(g, K_HOME)
        bh = expect(g, "line", caret=0)
        r.ev["scroll"] = {"scrollX": b["scrollX"], "caretX": cx, "textW": b["textRect"]["w"], "lines": b["lineCount"],
                          "afterHome": [bh["caret"], bh["scrollX"]]}
        r.cell("LINE-scroll", "74 characters scroll the one-line box sideways with the caret in view, one line; Home "
               "scrolls back to 0", b["scrollX"] > 0 and 0 <= cx <= b["textRect"]["w"] and b["lineCount"] == 1
               and bh["scrollX"] == 0, r.ev["scroll"])
        close_screen(g)
        r.end(results)
    except Stop as e:
        r.end(results, "stopped: %s" % e)


# ---- the co-op row ----------------------------------------------------------------------------------------------

def coop(g):
    return q(g, {"cmd": "get_coop"})


def has(g, name):
    return any(name in s for s in tcr.stack(g))


def row_coop(client, results):
    r = Row("COOP", ["COOP-chat", "COOP-gift", "COOP-notes", "COOP-controls"])
    c = client
    try:
        bs = q(c, {"cmd": "battle_state"})
        pre = {"stack": tcr.stack(c), "giftSelectedId": bs.get("giftSelectedId"), "chatMenu": bs.get("chatMenuExists"),
               "keyChat": coop(c).get("keyChat"), "chatActive": coop(c).get("chatActive")}
        r.ev["pre"] = pre
        if not (pre["stack"][-1:] == ["BattlescapeState"] and (pre["giftSelectedId"] or -1) >= 0 and pre["chatMenu"]
                and pre["keyChat"] == K_Y and pre["chatActive"] is False):
            raise Stop("precondition: the client on its battle with a gift target, a chat, chat key Y: %s" % js(pre))
        open_screen(c)

        type_text(c, "yes")
        try:
            b = expect(c, "multi", text="yes")
        except Stop:
            b = box(c, "multi")
        chat = coop(c).get("chatActive")
        r.ev["chat"] = {"text": b.get("text"), "chatActive": chat}
        r.cell("COOP-chat", "typing \"yes\" with the box focused lands in the box and the chat stays closed",
               b.get("text") == "yes" and chat is False, r.ev["chat"])
        if chat:
            key(c, K_ESCAPE, 27)
            wait_for("the chat closed", lambda: coop(c).get("chatActive") is False)
        set_box(c, "multi", "yes")

        key(c, K_KP2, ord("2"))
        try:
            b = expect(c, "multi", text="yes2")
        except Stop:
            b = box(c, "multi")
        time.sleep(1.0)
        gift = has(c, "GiftSoldierMenu")
        r.ev["gift"] = {"text": b.get("text"), "giftMenu": gift, "stack": tcr.stack(c)}
        r.cell("COOP-gift", "keypad 2 with Num Lock types \"2\" and opens no gift screen",
               b.get("text") == "yes2" and not gift, r.ev["gift"])
        if gift:
            q(c, {"cmd": "cancel_dialog"})
            wait_for("the gift screen closed", lambda: not has(c, "GiftSoldierMenu"))
        set_box(c, "multi", "yes2")

        key(c, K_N, 14, mod="ctrl")
        time.sleep(1.0)
        must(c, {"cmd": "inject_input", "kind": "modstate", "mod": "none"})
        notes = has(c, "NotesState")
        b = box(c, "multi")
        r.ev["notes"] = {"text": b.get("text"), "notes": notes, "stack": tcr.stack(c)}
        r.cell("COOP-notes", "Ctrl+N opens no notes screen and types nothing", b.get("text") == "yes2" and not notes,
               r.ev["notes"])
        if notes:
            key(c, K_ESCAPE, 27)
            wait_for("the notes screen closed", lambda: not has(c, "NotesState"))

        close_screen(c)
        wait_for("the battle on top", lambda: tcr.stack(c)[-1:] == ["BattlescapeState"])
        time.sleep(0.25)
        ctl = {}
        key(c, K_Y, K_Y)
        ctl["chat"] = bool(wait_quiet(lambda: coop(c).get("chatActive") is True))
        key(c, K_ESCAPE, 27)
        wait_for("the chat closed", lambda: coop(c).get("chatActive") is False)
        time.sleep(0.25)
        key(c, K_KP2, ord("2"))
        ctl["gift"] = bool(wait_quiet(lambda: has(c, "GiftSoldierMenu")))
        if ctl["gift"]:
            q(c, {"cmd": "cancel_dialog"})
            wait_for("the gift screen closed", lambda: not has(c, "GiftSoldierMenu"))
        time.sleep(0.25)
        key(c, K_N, 14, mod="ctrl")
        ctl["notes"] = bool(wait_quiet(lambda: has(c, "NotesState")))
        must(c, {"cmd": "inject_input", "kind": "modstate", "mod": "none"})
        if ctl["notes"]:
            key(c, K_ESCAPE, 27)
            wait_for("the notes screen closed", lambda: not has(c, "NotesState"))
        ctl["stack"] = tcr.stack(c)
        r.ev["controls"] = ctl
        r.cell("COOP-controls", "with the text box screen closed, Y opens the chat, keypad 2 the gift screen, Ctrl+N "
               "the notes screen", ctl["chat"] and ctl["gift"] and ctl["notes"], ctl)
        r.end(results)
    except Stop as e:
        r.end(results, "stopped: %s" % e)


# ---- boots ------------------------------------------------------------------------------------------------------

BOOT_A_ROWS = (row_type, row_wrap, row_caret, row_scroll, row_limit, row_edit, row_click, row_tab, row_esc, row_line)
ALL_CELLS = ["TYPE-readback", "WRAP-lines", "CARET-keys", "SCROLL-overflow", "SCROLL-pages", "SCROLL-wheel",
             "SCROLL-follow", "LIMIT-multi", "LIMIT-line", "EDIT-backspace", "EDIT-delete", "CLICK-multi", "CLICK-line",
             "TAB-focus", "TAB-repeat", "ESC-kept", "LINE-enter", "LINE-scroll", "COOP-chat", "COOP-gift",
             "COOP-notes", "COOP-controls", "no_crash"]


def shut(g, rcs):
    try:
        g.shutdown()
    except Exception as e:
        print("shutdown %s: %s" % (g.name, short(e, 200)), flush=True)
    rcs[g.name] = g.proc.poll() if g.proc else None


def main():
    t0, c0, crash0, results, rcs = time.time(), tcr.cpu_now(), tcr.crash_names(), {}, {}
    print("[test_player_report_textarea] slot %d, exe %s, cpu %s" % (harness.HARNESS_SLOT, harness.EXE,
                                                                    harness.cpu_load()), flush=True)
    d = make_user_dir("player_report_textarea")
    g = GameClient("player-report-textarea", None, d)
    booted = False
    try:
        g.spawn()
        g.connect(timeout=W_BOOT)
        which, seq = tcr.settle(g, W_BOOT)
        booted = which == "menu"
        if not booted:
            print("CAPTURE boot A: %s" % js({"settled": which, "tops": seq, "log": tcr.log_lines(d, tags=None, n=40)}),
                  flush=True)
    except Exception as e:
        print("CAPTURE boot A: %s" % js({"error": short(e), "log": tcr.log_lines(d, tags=None, n=40)}), flush=True)
    if booted:
        for fn in BOOT_A_ROWS:
            run_row(fn, g, results)
    shut(g, rcs)

    host = GameClient("player-report-textarea-host", None, make_user_dir("player_report_textarea_host"))
    client = GameClient("player-report-textarea-client", None, make_user_dir("player_report_textarea_client"))
    try:
        t1 = time.time()
        tcg.bring_up(host, client, COOP_KEY)
        print("boot B: the co-op battle is up in %.1f s" % (time.time() - t1), flush=True)
        run_row(row_coop, client, results)
    except Exception as e:
        print("CAPTURE boot B: %s" % js({"error": short(e, 600), "host": tcr.stack(host), "client": tcr.stack(client)}),
              flush=True)
    for gc in (client, host):
        shut(gc, rcs)

    new = sorted(tcr.crash_names() - crash0)
    results["no_crash"] = not new and all(rc == 0 for rc in rcs.values()) and len(rcs) == 3
    print("%s no_crash: no new crash_* file and every boot exited 0 (seen: new %s, exit codes %s)"
          % ("PASS" if results["no_crash"] else "FAIL", new, rcs), flush=True)
    for c in ALL_CELLS:
        results.setdefault(c, False)
    failed = [c for c in ALL_CELLS if not results[c]]
    print("\ntest_player_report_textarea: %d/%d cells passed (fail=%s) in %.1fs, cpu %s %%" % (
        len(ALL_CELLS) - len(failed), len(ALL_CELLS), failed, time.time() - t0, tcr.cpu_pct(c0, tcr.cpu_now())),
        flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
