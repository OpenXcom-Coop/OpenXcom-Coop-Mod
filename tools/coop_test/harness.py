"""Test harness driver for the OpenXcom coop mod.

Talks to the in-game TestServer (src/CoopMod/TestServer.cpp), which is enabled
by setting the OXC_TEST_PORT environment variable on a game instance. Protocol:
newline-delimited JSON over TCP on 127.0.0.1:<port>.

Typical use: spawn two instances (host + client) with isolated -user folders,
drive both through save-load / host / join / lobby, then assert on soldiers.

Port-file failures preserve a bounded operation history, post-failure metadata
and up to 64 KiB of the game log in TEMP/oxc-coop-port-diagnostics. The report
path is printed; diagnostics do not retry a denied read or change its failure.
"""

import atexit
from collections import deque
import datetime
import glob
import json
import errno
import os
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import re

if os.name == "nt":
    import msvcrt
else:
    import fcntl

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    # kernel32 with use_last_error so a failed CreateFileW below surfaces its
    # own GetLastError - the actual failing call's code, not a later reopen's.
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _CreateFileW = _kernel32.CreateFileW
    _CreateFileW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    _CreateFileW.restype = wintypes.HANDLE  # c_void_p; avoids c_int truncation
    _CloseHandle = _kernel32.CloseHandle
    _CloseHandle.argtypes = (wintypes.HANDLE,)
    _CloseHandle.restype = wintypes.BOOL

    _GENERIC_READ = 0x80000000
    _FILE_SHARE_READ = 0x00000001
    _FILE_SHARE_WRITE = 0x00000002
    _FILE_SHARE_DELETE = 0x00000004
    _OPEN_EXISTING = 3
    _FILE_ATTRIBUTE_NORMAL = 0x00000080
    _INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    def _port_file_opener(path, flags):
        """Read while the publisher's rename handle still holds DELETE access.

        Ordinary Windows open() omits FILE_SHARE_DELETE and can collide with
        that handle after the final name becomes visible. Granting the missing
        share bit removes this race without suppressing genuine access errors.
        """
        # lpSecurityAttributes = NULL -> the returned handle is non-inheritable.
        handle = _CreateFileW(
            path, _GENERIC_READ,
            _FILE_SHARE_READ | _FILE_SHARE_WRITE | _FILE_SHARE_DELETE,
            None, _OPEN_EXISTING, _FILE_ATTRIBUTE_NORMAL, None)
        if handle is None or handle == _INVALID_HANDLE_VALUE:
            error = ctypes.WinError(ctypes.get_last_error())
            error.filename = path
            raise error
        owns_handle = True
        try:
            # Ownership transfers to the fd; closing the file object (fd) closes
            # the handle. O_NOINHERIT keeps the CRT fd non-inheritable too.
            fd = msvcrt.open_osfhandle(handle, flags | os.O_NOINHERIT)
            owns_handle = False
            return fd
        finally:
            if owns_handle and not _CloseHandle(handle):
                raise ctypes.WinError(ctypes.get_last_error())

    # about 20 s after a game starts, Windows 11 power throttling stops honouring the 1 ms timer
    # period SDL requests for a process with no visible window, so the game loop's SDL_Delay(1) and the test server's
    # 1 ms socket wait each take ~15.6 ms and every test-server call ~31 ms instead of ~3. Opting the game out of that
    # throttling keeps SDL's 1 ms period for the whole run. Test harness only (players' games are untouched); best
    # effort: an OS without the flag refuses the call and nothing changes.
    class _PowerThrottlingState(ctypes.Structure):
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

    _OpenProcess = _kernel32.OpenProcess
    _OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _OpenProcess.restype = wintypes.HANDLE
    _SetProcessInformation = _kernel32.SetProcessInformation
    _SetProcessInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    _SetProcessInformation.restype = wintypes.BOOL
    _PROCESS_SET_INFORMATION = 0x0200
    _PROCESS_POWER_THROTTLING = 4  # PROCESS_INFORMATION_CLASS ProcessPowerThrottling
    _POWER_THROTTLING_IGNORE_TIMER_RESOLUTION = 0x4

    def _keep_timer_resolution(pid):
        """ControlMask IGNORE_TIMER_RESOLUTION with StateMask 0: the system always honours the game's timer
        period. Returns 0, or the Windows error code."""
        handle = _OpenProcess(_PROCESS_SET_INFORMATION, False, pid)
        if not handle:
            return ctypes.get_last_error() or -1
        try:
            state = _PowerThrottlingState(1, _POWER_THROTTLING_IGNORE_TIMER_RESOLUTION, 0)
            if not _SetProcessInformation(handle, _PROCESS_POWER_THROTTLING, ctypes.byref(state), ctypes.sizeof(state)):
                return ctypes.get_last_error() or -1
            return 0
        finally:
            _CloseHandle(handle)
else:
    # Non-Windows: open(..., opener=None) is the default open, unchanged.
    _port_file_opener = None

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# OXC_TEST_EXE points the whole suite at a different build - e.g.
# bin/x64/Release-nofix/OpenXcom.exe, to watch a regression test go red against
# a binary without the fix. The exe's own directory supplies the game data, so
# that tree has to be staged (tools/worktree_bootstrap.ps1).
EXE = os.environ.get("OXC_TEST_EXE") or os.path.join(REPO, "bin", "x64", "Release", "OpenXcom.exe")
TEMP_ROOT = os.environ.get("TEMP") or os.environ.get("TMPDIR") or tempfile.gettempdir()
TEST_ROOT = os.path.join(TEMP_ROOT, "oxc-coop-test")


def path_start_in_report(path, home=os.path.expanduser("~")):
    """How a path starts in a report, which hides every home folder by its place: "<home>", or the path as it is. The name
    in the folder does not matter: Windows also writes C:\\Users\\RUNNER~1 for C:\\Users\\runneradmin."""
    usual = re.match(r"([a-z]:[\\/]+users|/(var/)?home|/users)[\\/]+[^\\/]", path, re.IGNORECASE)
    return "<home>" if usual or path.startswith(os.path.join(home, "")) else path


# how a path in TEMP_ROOT starts in a report. On Linux TEMP_ROOT is not in the home folder.
REPORT_TEMP_ROOT = path_start_in_report(TEMP_ROOT)

# --- Ephemeral-port model (both socket kinds are OS-assigned) ----------------
# There are NO fixed ports any more. Two socket kinds, both ephemeral:
#
#   1. TestServer control socket. The game is always spawned with
#      OXC_TEST_PORT=0, so it binds an OS-assigned port and writes the actual
#      value to <user_dir>/testserver_port.txt (atomic write+rename). connect()
#      polls that file, then dials the reported port - it never guesses. The
#      integer still passed positionally to GameClient(name, N, dir) is now just
#      a label; it does NOT bind (see GameClient.__init__). A GameClient built
#      with user_dir=None keeps the old fixed-port behaviour so a repro tool can
#      attach to a pre-spawned instance on a known port.
#
#   2. Coop game-to-game sockets (TCP + UDP). The host binds ephemeral and the
#      EXISTING TestServer responses report the actual bound port; cmd() below
#      does this transparently: a host_tcp/host_udp/host_menu_host is rewritten
#      to ask for port "0", and the actual port from the response is stashed
#      under the ORIGINAL port value the test passed (which the paired
#      join_tcp/join_udp reuses as a rendezvous KEY, not a socket). So every
#      caller - session.new_campaign, the module-global PORT constants, the
#      pvp/shared/skirmish fixtures - migrates to ephemeral with no per-test
#      edits: the literal they pass is only an in-process key linking a host to
#      its client. UDP `localport` is forced to "0" too (OS-assigned client bind).
#
# This kills the fixed-port collision/linger class outright (CI 31999655291:
# "test server not reachable on :49900" was a prior scenario's instance still
# holding the port). The lane machinery below keeps only what still names
# shared state: the per-slot machine lock and the s{slot}_ user-dir prefix. No
# port bands, so K is no longer capped by the 65535 ceiling.
HARNESS_SLOT = int(os.environ.get("OXC_HARNESS_SLOT", "0"))
# this lane's own crash folder. Every game spawn() starts writes its crash files (the co-op
# CrashHandler's crash_*.log / crash_*.dmp) here, not in the <exe dir>/crashlogs every lane shares, so a crash in
# one lane is never counted by another lane's test. The game reads OXC_CRASHLOG_DIR; a game started any other way
# (a player, manual_session.py) keeps <exe dir>/crashlogs. One test runs per slot at a time (the slot lock below).
CRASH_DIR = os.path.join(os.path.dirname(os.path.abspath(EXE)), "crashlogs", "s%d" % HARNESS_SLOT)
# this lane's own port for finding rooms on the local network. Only one game on a computer can hold it, and it answers for
# every game that asks 127.0.0.1, so a room test in one lane would find the room of another lane. A player's game uses 39002.
LAN_PORT = 39002 + 2 * HARNESS_SLOT

# Coop bring-up commands whose response carries the host's actual (ephemeral)
# bound port, and the join commands that must reuse it. cmd() bridges the two,
# keyed on the (now inert) port literal the test passes to both sides.
_COOP_HOST_CMDS = frozenset(("host_tcp", "host_udp", "host_menu_host"))
_COOP_JOIN_CMDS = frozenset(("join_tcp", "join_udp", "direct_connect_join"))
# commands that press a start: before them every player in the lobby has to be READY (auto_ready)
_START_CMDS = frozenset(("lobby_action", "lobby_start_campaign", "lobby_resume_campaign", "newbattle_ok"))
# {rendezvous_key -> actual ephemeral coop port}. Process-global: a test's host
# and client GameClients share it; run_parallel gives each test its own process,
# so keys never cross runs. Distinct live pairs must use distinct keys (the same
# invariant the old per-port model relied on).
_EPHEMERAL_COOP_PORTS = {}

# the GameClient that hosted each rendezvous key (with the port it reported and its
# transport) and the GameClients that joined it. Process-global, like _EPHEMERAL_COOP_PORTS.
_COOP_HOSTS = {}
_COOP_JOINERS = {}
# every GameClient whose spawn() started a game in this process; _reap_spawned_games reads it.
_SPAWNED = []
# the longest a join_tcp waits for its host's lobby listener, in seconds; then it FAILS with a dump.
LISTEN_WAIT_S = 60
# the TestServer get_coop fields that say where a coop connection stands.
_JOIN_VIEW = ("onConnect", "coopDialog", "serverOwner", "coopSession", "clientName")
PORT_FILE_NAME = "testserver_port.txt"
KILLED_RETURN_CODE = 1 if os.name == "nt" else -signal.SIGKILL

# Per-slot harness lock: suites are stateful (shared TEST_ROOT under %TEMP%, one
# game instance per s{slot}_ user dir), so two runs on the SAME slot would
# collide on those user dirs even though ports are now ephemeral. First
# spawn in a process takes its slot's lock; the OS releases it when the process
# exits (including on crash). Slot 0 keeps the historical lock name so it still
# serialises against a non-slotted / old-harness run — e.g. two git worktrees.
_LOCK_PATH = os.path.join(
    TEMP_ROOT,
    "oxc-coop-harness.lock" if HARNESS_SLOT == 0
    else "oxc-coop-harness.slot%d.lock" % HARNESS_SLOT)
_lock_handle = None
_PORT_FILE_HISTORY = deque(maxlen=128)


def _port_file_event(operation, **fields):
    event = dict(fields, operation=operation,
                 wall=datetime.datetime.now().astimezone().isoformat(timespec="milliseconds"),
                 monotonic=time.monotonic(), pid=os.getpid(),
                 tid=threading.get_native_id(), slot=HARNESS_SLOT,
                 lock_held=_lock_handle is not None)
    _PORT_FILE_HISTORY.append(event)
    return event


def _port_file_error(exc):
    return {"type": type(exc).__name__, "message": str(exc),
            "errno": getattr(exc, "errno", None),
            "winerror": getattr(exc, "winerror", None),
            "filename": getattr(exc, "filename", None)}


def _report_port_file_error(operation, exc, user_dir, **fields):
    event = _port_file_event(operation, error=_port_file_error(exc),
                             user_dir=user_dir, **fields)
    payload = {"failure": event, "history": list(_PORT_FILE_HISTORY),
               "test": os.path.abspath(sys.argv[0]), "exe": EXE,
               "lock_path": _LOCK_PATH, "post_failure_metadata": []}
    port_file = os.path.join(user_dir, PORT_FILE_NAME)
    for path in (user_dir, port_file, port_file + ".tmp"):
        observation = {"path": path, "monotonic": time.monotonic()}
        try:
            st = os.stat(path)
            observation.update(size=st.st_size, mode=st.st_mode,
                               mtime_ns=st.st_mtime_ns, ctime_ns=st.st_ctime_ns,
                               device=st.st_dev, inode=st.st_ino,
                               file_attributes=getattr(st, "st_file_attributes", None))
        except OSError as snapshot_error:
            observation["error"] = _port_file_error(snapshot_error)
        payload["post_failure_metadata"].append(observation)
    try:
        with open(os.path.join(user_dir, "openxcom.log"), "rb") as game_log:
            game_log.seek(0, os.SEEK_END)
            size = game_log.tell()
            game_log.seek(max(0, size - 65536))
            payload["game_log_tail"] = game_log.read(65536).decode("utf-8", errors="replace")
            payload["game_log_tail_truncated"] = size > 65536
    except OSError as log_error:
        payload["game_log_error"] = _port_file_error(log_error)
    # Outside the instance directory: the next make_user_dir() must not erase it.
    diagnostics_dir = os.path.join(TEMP_ROOT, "oxc-coop-port-diagnostics")
    report_path = os.path.join(diagnostics_dir, f"port-file-{os.getpid()}-{time.time_ns()}.json")
    try:
        os.makedirs(diagnostics_dir, exist_ok=True)
        with open(report_path, "x", encoding="utf-8") as report:
            json.dump(payload, report, indent=2)
    except OSError as report_error:
        print("[harness-port-file] diagnostic-write-failed " +
              json.dumps(_port_file_error(report_error)), file=sys.stderr, flush=True)
        print("[harness-port-file] " + json.dumps(payload), file=sys.stderr, flush=True)
    else:
        print("[harness-port-file] " + json.dumps(dict(event, report=report_path)),
              file=sys.stderr, flush=True)


def _acquire_machine_lock(timeout=3600):
    global _lock_handle
    if _lock_handle is not None:
        return
    h = open(_LOCK_PATH, "a")
    deadline = time.time() + timeout
    waited = False
    while True:
        try:
            if os.name == "nt":
                msvcrt.locking(h.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(h.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            _lock_handle = h  # held for process lifetime
            if waited:
                print("[harness] slot-%d lock acquired" % HARNESS_SLOT)
            return
        except OSError as exc:
            if os.name != "nt" and exc.errno not in (errno.EACCES, errno.EAGAIN):
                h.close()
                raise
            if time.time() > deadline:
                h.close()
                raise TimeoutError(
                    "another coop harness run holds " + _LOCK_PATH)
            if not waited:
                print("[harness] waiting for slot-%d harness lock "
                      "(another run holds it)..." % HARNESS_SLOT)
                waited = True
            time.sleep(5)

# Time accounting: when OXC_TIMELOG is set, append one CSV row per event to
# that file (header ts_iso,agent,role,event,detail). Tagged with OXC_AGENT
# (default "unknown"); role is fixed "harness" so these automatic rows are
# visually distinct from rows other tools write to the same file. NEVER
# raises - a timing-accounting failure must not fail a test.
_TIMELOG_EXIT_CODE = [0]


def _timelog(event, detail=""):
    path = os.environ.get("OXC_TIMELOG")
    if not path:
        return
    # ~690 of the ~790 rows a session writes are the spawn tier and only a
    # boot-time analysis needs them; OFF unless OXC_TIMELOG_SPAWNS=1.
    # test_start/test_end keep emitting under OXC_TIMELOG.
    if event in ("spawn", "spawn_end") and not os.environ.get("OXC_TIMELOG_SPAWNS"):
        return
    try:
        agent = os.environ.get("OXC_AGENT", "unknown")
        ts = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        row = "%s,%s,%s,%s,%s\n" % (
            ts, agent, "harness", event, str(detail).replace(",", ";"))
        with open(path, "a", encoding="utf-8") as f:
            f.write(row)
    except OSError:
        pass


_orig_sys_exit = sys.exit


def _tracking_sys_exit(code=None):
    # sys.exit(None) / sys.exit() means success (0); sys.exit("message")
    # prints the message and the PROCESS exit code is 1, not the string -
    # mirror that so test_end's detail reports the real process exit code.
    if code is None:
        _TIMELOG_EXIT_CODE[0] = 0
    elif isinstance(code, int):
        _TIMELOG_EXIT_CODE[0] = code
    else:
        _TIMELOG_EXIT_CODE[0] = 1
    _orig_sys_exit(code)


sys.exit = _tracking_sys_exit


_orig_excepthook = sys.excepthook


def _tracking_excepthook(exc_type, exc, tb):
    # an uncaught exception never calls sys.exit; Python reports it through this hook and the
    # process exits 1, so test_end must say 1, not the default 0 (an uncaught KeyboardInterrupt exits with the
    # OS's Ctrl-C code and is logged 1: non-zero, never 0). Then the original hook prints it as before.
    _TIMELOG_EXIT_CODE[0] = 1
    _orig_excepthook(exc_type, exc, tb)


sys.excepthook = _tracking_excepthook


def _timelog_test_end():
    _timelog("test_end", "%s exit=%s" % (
        os.path.basename(sys.argv[0]), _TIMELOG_EXIT_CODE[0]))


# "at harness import" - this module body runs exactly once per process
# (import caching), the first time any test script imports it.
_timelog("test_start", os.path.basename(sys.argv[0]))
atexit.register(_timelog_test_end)

# A known-good land tile for first-base placement (place_first_base rejects
# water). Shared by the fresh-campaign tests so they need no pre-existing save.
LAND_LON, LAND_LAT = 0.7063353365604198, -0.5070346730015731

# Hermetic options.cfg: pin the stock `xcom1` master (no external mods, no
# reading of the machine's real config) with intro/audio/mouse-capture off and
# a small windowed display. OpenXcom defaults every unspecified key and rescans
# the other stock mods as inactive. Data (UFO/TFTD/standard/common) resolves
# from the exe's own dir, so this runs on any machine with a built OpenXcom.exe.
#
# language: en-US for every harness game. Left empty, the game picks the
# machine's own locale (Game.cpp's Options::language fallback), and the tests
# compare English strings - on a non-English machine every pinned text failed.
#
# battleEdgeScroll: 0 (SCROLL_NONE, Options.h:30) for every harness game.
# Under the dummy SDL video driver the mouse sits at (0,0), and
# Game::run replays that position as a synthetic mouse motion on every state
# re-init. With the default SCROLL_AUTO (2), a re-init with a live battlescape
# on top (e.g. any popup closed after the host's phase Active) makes
# Camera::mouseOver start the edge-scroll timer, and the camera then drifts
# (8,4) per step after every centring until a real button-down, so a verified
# click pixel resolves off its tile. A harness artifact: no player's mouse is
# parked on the corner by the driver. A caller's explicit `options` entry still
# wins: make_user_dir splices it ABOVE these keys, and the engine's options.cfg
# reader takes the first matching key (Yaml.cpp findChildNode).
HERMETIC_OPTIONS = """\
mods:
  - active: true
    id: xcom1
options:
  language: en-US
  displayWidth: 640
  displayHeight: 400
  fullscreen: false
  borderless: false
  captureMouse: false
  playIntro: false
  musicVolume: 0
  soundVolume: 0
  uiVolume: 0
  battleEdgeScroll: 0
"""


# The game names a screen or widget by typeid().name(): "class OpenXcom::X" from MSVC, "N8OpenXcom<len>XE" from
# gcc/clang. The tests compare the MSVC form, so every reply is put into it. A Windows reply never matches.
_ITANIUM_NAME = re.compile(r"\bN8OpenXcom(\d+)(\w+)")


def msvc_names(text):
    def one(m):
        n, rest = int(m.group(1)), m.group(2)
        return "class OpenXcom::" + rest[:n] + rest[n + 1:] if rest[n:n + 1] == "E" else m.group(0)
    text = _ITANIUM_NAME.sub(one, text)
    return re.sub(r'("(?:startedTop|topBefore|topAfterNextFrame)"\s*:\s*")class OpenXcom::', r"\1", text)  # sent bare


if os.name != "nt":
    import builtins
    import ctypes
    import types
    _open = builtins.open

    class _GameLog:
        """An openxcom.log opened for reading: raw offsets, translated names."""
        def __init__(self, f): self._f = f
        def __getattr__(self, name): return getattr(self._f, name)
        def __enter__(self): return self
        def __exit__(self, *exc): self._f.close()
        def _t(self, d): return msvc_names(d) if isinstance(d, str) else msvc_names(d.decode("latin-1")).encode("latin-1")
        def read(self, *a): return self._t(self._f.read(*a))
        def readline(self, *a): return self._t(self._f.readline(*a))
        def readlines(self, *a): return [self._t(x) for x in self._f.readlines(*a)]
        def __iter__(self): return (self._t(x) for x in self._f)

    def _open_log(path, mode="r", *a, **kw):
        f = _open(path, mode, *a, **kw)
        return _GameLog(f) if str(path).endswith("openxcom.log") and "r" in mode else f

    builtins.open = _open_log

    def _proc_stat_times():
        """(idle, kernel with idle, user) of all processors in 100 ns units, as GetSystemTimes gives them."""
        if not os.path.exists("/proc/stat"):
            return 0, 0, 0
        with _open("/proc/stat") as f:
            user, nice, system, idle, iowait, irq, softirq = [int(x) for x in f.readline().split()[1:8]]
        unit = 10000000 // os.sysconf("SC_CLK_TCK")
        idle += iowait
        return idle * unit, (system + irq + softirq + idle) * unit, (user + nice) * unit

    def _get_system_times(*refs):
        """kernel32.GetSystemTimes for the tests that read it: fills the FILETIMEs behind the three byref()s."""
        for ref, value in zip(refs, _proc_stat_times()):
            ref._obj.dwHighDateTime, ref._obj.dwLowDateTime = value >> 32, value & 0xFFFFFFFF
        return 1
    ctypes.windll = types.SimpleNamespace(kernel32=types.SimpleNamespace(
        GetSystemTimes=_get_system_times, SetThreadExecutionState=lambda *a: 1))


def process_cpu_seconds(proc):
    """The processor time that a running process (a Popen) has used so far, in seconds."""
    if os.name != "nt":
        with open("/proc/%d/stat" % proc.pid, encoding="ascii", errors="replace") as f:
            fields = f.read().rsplit(")", 1)[1].split()
        return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
    times = [ctypes.c_ulonglong() for _ in range(4)]
    if not ctypes.windll.kernel32.GetProcessTimes(ctypes.c_void_p(int(proc._handle)), *[ctypes.byref(t) for t in times]):
        raise OSError("GetProcessTimes failed")
    return (times[2].value + times[3].value) / 1e7


# The silent players of silent.py, None in an ordinary run. CLIENT_SEAT is the seat of the test's client in saves, logs and
# reports: behind two silent players the client is player 4. In commands and answers it is always seat 1.
SILENT, CLIENT_SEAT = None, 1
if os.environ.get("OXC_SILENT_PLAYERS"):
    import silent
    SILENT, CLIENT_SEAT = silent.SilentPlayers(), silent.CLIENT_SEAT


def machines(host, client):
    """[host, client] as a flat list. `client` may be a list of clients: the helpers that take a pair also drive a game
    with three or four players that way."""
    return [host] + (list(client) if isinstance(client, (list, tuple)) else [client])


def file_created(path):
    """When a file was created, in seconds since 1970. st_ctime says that on Windows only."""
    if os.name == "nt":
        return os.stat(path).st_ctime
    return float(subprocess.check_output(["stat", "-c", "%.9W", path]))


class GameClient:
    """One running game instance + its command socket."""

    def __init__(self, name, port=None, user_dir=None):
        self.name = name
        self.user_dir = user_dir
        # Control socket is OS-assigned ephemeral: the game binds port 0 and
        # writes the actual port to <user_dir>/PORT_FILE_NAME, which connect()
        # reads back. The positional `port` is now only a label and does NOT
        # bind - EXCEPT for the attach-to-a-running-instance case (user_dir is
        # None), where there is no file to read so the caller's port is used
        # directly (repro tooling). self.port is the resolved port, filled in by
        # connect().
        self._fixed_port = int(port) if (user_dir is None and port) else None
        self.port = self._fixed_port
        self.proc = None
        self._shutdown_proc = None
        self._spawned_at = None
        self.sock = None
        self.buf = b""
        self._request_id = 0

    @property
    def _port_file(self):
        return os.path.join(self.user_dir, PORT_FILE_NAME) if self.user_dir else None

    def spawn(self, extra_args=()):
        _port_file_event("spawn_requested", user_dir=self.user_dir,
                         previous_game_pid=self.proc.pid if self.proc else None,
                         previous_returncode=self.proc.poll() if self.proc else None)
        _acquire_machine_lock()
        _port_file_event("spawn_lock_acquired", user_dir=self.user_dir)
        _timelog("spawn", "%s port=%s" % (self.name, self.port))
        env = os.environ.copy()
        # Ephemeral by default (OXC_TEST_PORT=0 -> the game picks a free control
        # port and reports it via PORT_FILE_NAME). Remove any stale port file
        # first so connect() cannot read a value from a previous spawn. A
        # fixed-port GameClient (user_dir=None) keeps its explicit port.
        if self._fixed_port is None:
            env["OXC_TEST_PORT"] = "0"
            _port_file_event("stale_file_check", path=self._port_file)
            if self._port_file and os.path.exists(self._port_file):
                removal = _port_file_event("stale_file_remove_begin", path=self._port_file)
                try:
                    os.remove(self._port_file)
                except OSError as exc:
                    _report_port_file_error("stale_file_remove_failed", exc, self.user_dir)
                else:
                    event = _port_file_event("stale_file_removed", path=self._port_file,
                                             started=removal["wall"],
                                             started_monotonic=removal["monotonic"])
                    print("[harness-port-file] " + json.dumps(event), flush=True)
            else:
                _port_file_event("stale_file_not_observed", path=self._port_file)
        else:
            env["OXC_TEST_PORT"] = str(self._fixed_port)
        # HEADLESS BY DEFAULT. Every boot_check, repro_*, test_* and SP-smoke
        # run funnels through this one spawn(); a windowed instance opens a
        # real window and STEALS FOCUS from whoever is using the machine. A
        # fixture re-roll boots two instances per attempt, ten-plus attempts
        # in a row.
        #
        # Windowed is an explicit OPT-IN, using the same OXC_HARNESS_WINDOWED
        # predicate as run_parallel.py, so the repo has one convention. Set it
        # only when a person wants to watch; no test ever should.
        if not env.get("OXC_HARNESS_WINDOWED"):
            env["SDL_VIDEODRIVER"] = "dummy"
            env["SDL_AUDIODRIVER"] = "dummy"
        if env.get("OXC_HARNESS_SOUND_FILE"):
            # What the game plays goes into audio.raw in its user folder (16 bit stereo), at about the speed of real
            # playing. The game holds the file until it ends.
            env["SDL_AUDIODRIVER"] = "disk"
            env["SDL_DISKAUDIOFILE"] = os.path.join(self.user_dir, "audio.raw")
            env["SDL_DISKAUDIODELAY"] = "40"
        # Kept for the opt-in windowed path: harmless under the dummy driver,
        # and it is what a windowed run wants.
        env["SDL_VIDEO_WINDOW_POS"] = "0,40" if "host" in self.name else "660,40"
        # the game writes its crash files into this lane's own folder.
        os.makedirs(CRASH_DIR, exist_ok=True)
        self._spawned_at = time.time()
        env["OXC_CRASHLOG_DIR"] = CRASH_DIR
        env["OXC_LAN_PORT"] = str(LAN_PORT)
        exe_dir = os.path.dirname(EXE) or "."
        if os.name == "nt":
            # Preserve the existing Windows launch path.
            launch_exe = EXE
        else:
            # POSIX resolves this relative to exe_dir after changing cwd.
            launch_exe = os.path.join(".", os.path.basename(EXE))
        args = [launch_exe, "-user", self.user_dir] + list(extra_args)
        popen_kwargs = {}
        if os.name == "nt":
            # Best-effort: ask Windows to start the window without activating it.
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 7  # SW_SHOWMINNOACTIVE
            popen_kwargs["startupinfo"] = si
        self.proc = subprocess.Popen(
            args, env=env, cwd=exe_dir, **popen_kwargs)
        if self not in _SPAWNED:  # only spawn() registers, so hand-spawned games are never reaped
            _SPAWNED.append(self)
        _port_file_event("spawned", user_dir=self.user_dir, game_pid=self.proc.pid)
        if os.name == "nt":
            _port_file_event("timer_resolution_kept", game_pid=self.proc.pid,
                             error=_keep_timer_resolution(self.proc.pid))

    def _resolve_port(self, deadline):
        """The control port to dial: the fixed one, or the ephemeral port the
        game reported by writing PORT_FILE_NAME. Polls the file within the same
        boot budget (no port-guessing)."""
        if self._fixed_port is not None:
            return self._fixed_port
        attempt = 0
        while time.time() < deadline:
            if self.proc and self.proc.poll() is not None:
                exc = RuntimeError(f"{self.name}: game exited early rc={self.proc.returncode}")
                _report_port_file_error("port_wait_game_exited", exc, self.user_dir,
                                        game_pid=self.proc.pid, game_returncode=self.proc.returncode)
                raise exc
            attempt += 1
            stage = "open"
            _port_file_event("port_read_begin", path=self._port_file, attempt=attempt,
                             game_pid=self.proc.pid if self.proc else None)
            try:
                with open(self._port_file, encoding="utf-8",
                          opener=_port_file_opener) as f:
                    stage = "read"
                    txt = f.read().strip()
                    stage = "close"
                stage = "parse"
                if txt:
                    p = int(txt)
                    if p > 0:
                        _port_file_event("port_resolved", path=self._port_file,
                                         attempt=attempt, port=p)
                        return p
                _port_file_event("port_not_ready", path=self._port_file, attempt=attempt,
                                 value=txt[:80])
            except (FileNotFoundError, ValueError) as exc:
                _port_file_event("port_not_ready", path=self._port_file, attempt=attempt,
                                 stage=stage, error=_port_file_error(exc))
            except OSError as exc:
                _report_port_file_error("port_read_failed", exc, self.user_dir,
                                        stage=stage, attempt=attempt,
                                        game_pid=self.proc.pid if self.proc else None,
                                        game_returncode=self.proc.poll() if self.proc else None)
                raise
            time.sleep(0.02)  # was 0.2 s; a boot reports its port ~0.2-0.5 s after spawn
        exc = TimeoutError(
            f"{self.name}: game never reported its test-server port "
            f"(no {self._port_file})")
        _report_port_file_error("port_wait_timeout", exc, self.user_dir, attempts=attempt,
                                game_pid=self.proc.pid if self.proc else None)
        raise exc

    def connect(self, timeout=60):
        deadline = time.time() + timeout
        # Boot budget is now spent purely on the game coming up and reporting its
        # port, then on the socket accepting - never on guessing a port.
        self.port = self._resolve_port(deadline)
        while time.time() < deadline:
            if self.proc and self.proc.poll() is not None:
                raise RuntimeError(f"{self.name}: game exited early rc={self.proc.returncode}")
            try:
                self.sock = socket.create_connection(("127.0.0.1", self.port), timeout=2)
                self.sock.settimeout(30)
                if self.cmd({"cmd": "ping"}).get("pong"):
                    print(f"[{self.name}] connected on :{self.port}")
                    # A co-op game starts only after every player in the lobby has pressed READY. Every game presses it
                    # by itself in a test. A test about READY switches that off after connect(). A build without the
                    # command answers with an error, which nobody reads.
                    self.cmd({"cmd": "auto_ready", "on": True})
                    # OXC_WIRE_ORDER=1 turns the wire_order_state setting on for
                    # EVERY instance the harness boots, so the whole suite runs with
                    # it on, unmodified. Unset or 0 leaves the default (off) untouched.
                    if os.environ.get("OXC_WIRE_ORDER", "").lower() in ("1", "true"):
                        self.cmd({"cmd": "parallel_state", "wire_order_state": True})
                        got = self.cmd({"cmd": "parallel_state"}).get("wireOrderState")
                        if got is not True:
                            raise RuntimeError(
                                f"{self.name}: OXC_WIRE_ORDER=1 but wire_order_state "
                                f"setting did not engage (readback={got!r})")
                        print(f"[{self.name}] wire_order_state ON (OXC_WIRE_ORDER)")
                    return
            except (ConnectionRefusedError, socket.timeout, OSError):
                self.sock = None
                time.sleep(0.1)
        raise TimeoutError(f"{self.name}: test server not reachable on :{self.port}")

    def _send(self, obj):
        self._request_id += 1
        request_id = self._request_id
        request = dict(obj)
        request["_requestId"] = request_id
        self.sock.sendall((json.dumps(request) + "\n").encode())
        while True:
            while b"\n" not in self.buf:
                try:
                    chunk = self.sock.recv(65536)
                except socket.timeout as exc:
                    raise TimeoutError(f"{self.name}: no reply to {obj.get('cmd')} within "
                                       f"{self.sock.gettimeout():g} s, timed out") from exc
                if not chunk:
                    raise ConnectionError(f"{self.name}: socket closed")
                self.buf += chunk
            line, self.buf = self.buf.split(b"\n", 1)
            response = json.loads(msvc_names(line.decode("utf-8")))
            response_id = response.get("_requestId")
            # Backward compatibility with an executable built before request
            # correlation was added. Once rebuilt, only the exact matching
            # response can satisfy this command.
            if response_id is None or response_id == request_id:
                # The id only pairs the reply with its request: callers compare
                # replies from two machines, whose ids differ.
                response.pop("_requestId", None)
                return response

    def cmd(self, obj):
        """One command to this game's test server and its answer."""
        if SILENT is None:
            return self._cmd(obj)
        SILENT.before(self, obj)
        answer = self._cmd(silent.renamed_command(obj) if CLIENT_SEAT != 1 else obj)
        SILENT.after(self, obj)
        return silent.renamed(answer) if CLIENT_SEAT != 1 else answer

    def _cmd(self, obj):
        # Ephemeral coop ports (see the module header). A coop HOST command is
        # rewritten to ask for an OS-assigned port ("0"); the actual port from
        # the response is stashed under the ORIGINAL literal so the paired JOIN
        # command (given the same literal by the test) dials the real one. The
        # literal is thus an in-process rendezvous key, never a bound port. A
        # COPY is rewritten so a caller reusing the dict in a retry loop is
        # unaffected.
        name = obj.get("cmd")
        if name in _COOP_JOIN_CMDS:
            self._wait_menu_init()
        if name in _COOP_HOST_CMDS and str(obj.get("port", "")) != "":
            key = str(obj["port"])
            obj = dict(obj)
            obj["port"] = "0"
            if "localport" in obj:
                obj["localport"] = "0"
            resp = self._send(obj)
            actual = resp.get("port")
            if actual:
                _EPHEMERAL_COOP_PORTS[key] = str(actual)
                # a TCP host unless the host window was asked for UDP (1 / 2) or hotseat (3)
                tcp = name == "host_tcp" or (name == "host_menu_host" and obj.get("visibility", 0) in (0, "0", None))
                _COOP_HOSTS[key] = (self, str(actual), "tcp" if tcp else "other")
            return resp
        if name in _COOP_JOIN_CMDS and str(obj.get("port", "")) != "":
            key = str(obj["port"])
            obj = dict(obj)
            obj["port"] = _EPHEMERAL_COOP_PORTS.get(key, obj["port"])
            if "localport" in obj:
                obj["localport"] = "0"
            # the client's connect thread makes ONE attempt (at once under the test server;
            # ~1.1 s after this command for players) and
            # never retries, while the host opens its listener on its own thread after host_tcp / host_menu_host
            # returned: never send join_tcp before the host reports that listener open.
            host = _COOP_HOSTS.get(key)
            if name == "join_tcp" and host is not None and host[2] == "tcp":
                _wait_host_listening(host[0], key, obj["port"], self)
            if self not in _COOP_JOINERS.setdefault(key, []):
                _COOP_JOINERS[key].append(self)
            if SILENT is not None:
                SILENT.before_join(self, obj)
            return self._send(obj)
        if name in _START_CMDS:
            self._wait_everybody_ready()
        return self._send(obj)

    def _wait_everybody_ready(self, timeout=10):
        """Before a command that starts a campaign or a battle: the READY that the other game presses by itself
        (auto_ready) may still be on its way, right after a join or a changed setting. Waits for nothing where READY is
        pressed by the test, outside a lobby and in a build without READY."""
        deadline = time.time() + timeout
        while self._send({"cmd": "lobby_state"}).get("readyPending") and time.time() < deadline:
            time.sleep(0.005)

    def _wait_menu_init(self, timeout=10):
        """The game pumps test commands BEFORE it inits a newly pushed state, so a join that lands before
        MainMenuState::init is wiped by that init's disconnectTCP + resetSession (test_lobby_polish, 2 of 16 runs once
        the client connected at once). Every join waits until get_state reports no main-menu init pending. A build
        without the field reports nothing, so nothing waits."""
        deadline = time.time() + timeout
        while self._send({"cmd": "get_state"}).get("mainMenuInitPending"):
            if time.time() > deadline:
                raise TimeoutError(f"{self.name}: main menu init still pending after {timeout} s; join not sent")
            time.sleep(0.005)

    def ok(self, obj):
        r = self.cmd(obj)
        if not r.get("ok"):
            raise RuntimeError(f"{self.name}: {obj.get('cmd')} failed: {r.get('error')}")
        return r

    def cmd_together(self, *objs):
        """Send several plain commands in ONE socket write, so the TestServer
        runs them in the same frame: nothing the game receives can be applied
        between them (a command sent on a stale view). Returns the responses in
        request order. No coop host/join port rewriting."""
        ids, lines = [], b""
        for obj in objs:
            self._request_id += 1
            request = dict(obj)
            request["_requestId"] = self._request_id
            ids.append(self._request_id)
            lines += (json.dumps(request) + "\n").encode()
        self.sock.sendall(lines)
        got = {}
        while len(got) < len(ids):
            while b"\n" not in self.buf:
                chunk = self.sock.recv(65536)
                if not chunk:
                    raise ConnectionError(f"{self.name}: socket closed")
                self.buf += chunk
            line, self.buf = self.buf.split(b"\n", 1)
            response = json.loads(msvc_names(line.decode("utf-8")))
            if response.get("_requestId") in ids:
                got[response.pop("_requestId")] = response
        return [got[i] for i in ids]

    # measured 2026-09-06, 1.0 s rounding cost ~2.2 s per battle
    # setup; 0.1 s is the measured value, not a guess.
    def wait_for(self, desc, predicate, timeout=90, interval=0.02):  # default was 0.1 s
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            last = predicate()
            if last:
                return last
            time.sleep(interval)
        _print_waiting_game(self)  # a timed-out wait shows what this game has on its screen,
        _print_pair_states()  # and where each coop pair's connection stands
        raise TimeoutError(f"{self.name}: timed out waiting for {desc} (last={last!r})")

    def kill(self):
        """Deliberately drop this test peer, validating and reaping the killed process."""
        if not self.proc or self.proc.poll() is not None:
            raise RuntimeError(f"{self.name}: cannot kill a game that is not running")
        _port_file_event("intentional_kill", user_dir=self.user_dir, game_pid=self.proc.pid)
        self.proc.kill()
        self.proc.wait(timeout=15)
        self.shutdown(expected_returncodes=(KILLED_RETURN_CODE,))

    def shutdown(self, *, expected_returncodes=(0,)):
        """Quit and reap the game; abnormal exits require an explicit expectation."""
        if self.proc is not None and self.proc is self._shutdown_proc:
            return
        if SILENT is not None:
            SILENT.before_end(self)
        shutdown = _port_file_event("shutdown_requested", user_dir=self.user_dir,
                                    game_pid=self.proc.pid if self.proc else None,
                                    expected_returncodes=expected_returncodes)
        forced_kill = False
        try:
            try:
                if self.sock and (not self.proc or self.proc.poll() is None):
                    self.sock.sendall((json.dumps({"cmd": "quit"}) + "\n").encode())
            except OSError as exc:
                _port_file_event("shutdown_quit_failed", user_dir=self.user_dir,
                                 error=_port_file_error(exc))
            if self.proc:
                try:
                    self.proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    forced_kill = True
                    _port_file_event("shutdown_wait_timeout", user_dir=self.user_dir,
                                     game_pid=self.proc.pid)
                    # dump the hung game's threads before the kill erases them
                    dump = _port_file_event("shutdown_dump", user_dir=self.user_dir, game_pid=self.proc.pid,
                                            **_dump_hung_game(self.proc, self.name))
                    print("[harness-dump] " + json.dumps(dump, default=str), flush=True)
                    self.proc.kill()
                    self.proc.wait(timeout=15)
        finally:
            if self.sock:
                self.sock.close()
                self.sock = None
                self.buf = b""
            returncode = self.proc.poll() if self.proc else None
            event = _port_file_event("shutdown_complete", user_dir=self.user_dir,
                                     game_pid=self.proc.pid if self.proc else None,
                                     game_returncode=returncode,
                                     forced_kill=forced_kill, started=shutdown["wall"],
                                     started_monotonic=shutdown["monotonic"])
            print("[harness-port-file] " + json.dumps(event), flush=True)
            _timelog("spawn_end", "%s port=%s" % (self.name, self.port))
        if self.proc and (forced_kill or returncode not in expected_returncodes):
            _print_crash_logs(self, returncode)
            exc = RuntimeError(
                f"{self.name}: shutdown failed: rc={returncode}, "
                f"expected={expected_returncodes}, forced_kill={forced_kill}")
            _report_port_file_error("shutdown_failed", exc, self.user_dir,
                                    game_pid=self.proc.pid, game_returncode=returncode,
                                    forced_kill=forced_kill)
            raise exc
        self._shutdown_proc = self.proc


def shutdown_clients(*clients):
    """Clean up every supplied peer before propagating any shutdown failures."""
    errors = []
    for client in clients:
        if client is None:
            continue
        try:
            client.shutdown()
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            errors.append(exc)
    if errors:
        raise RuntimeError("peer shutdown failed: " + "; ".join(map(str, errors))) from errors[0]


def _reap_spawned_games():
    """the process-exit backstop. A clean-up that stops at its first failed shutdown() (a
    `host.shutdown(); client.shutdown()` chain) or never reaches a game would leave that game running after Python
    exits. At exit, every game spawn() started in this process that is still running gets shutdown(): quit, the
    15 s wait, and a minidump before the kill if it hangs. Games started any other way (manual_session.py,
    repro74_setup.py) are never touched. One [harness-reap] line per game shut down; never raises; the exit code
    is unchanged."""
    for gc in list(_SPAWNED):
        proc = gc.proc
        if proc is None or proc.poll() is not None:
            continue
        line = {"name": gc.name, "pid": proc.pid}
        try:
            gc.shutdown()
        except Exception as exc:
            line["error"] = "%s: %s" % (type(exc).__name__, exc)
        line["rc"] = proc.poll()
        _port_file_event("reaped", user_dir=gc.user_dir, game_pid=proc.pid, game_returncode=line["rc"],
                         error=line.get("error"))
        print("[harness-reap] " + json.dumps(line, default=str), flush=True)


atexit.register(_reap_spawned_games)  # registered after _timelog_test_end's, so it runs first (LIFO)


def _wait_host_listening(host, key, port, joiner):
    """poll the host's get_coop until onConnect is 1 with serverOwner set, then return.
    connectionTCP::startTCPHost sets onConnect 1 right after SDLNet_TCP_Open opened the listener; a fresh process
    reads -1 before it, and a re-host joins the old host thread (whose exit sets -1) before starting the new one.
    A host that is not running is the caller's business: no wait. onConnect -3 / -6 or a 440 / 560 dialog on the host
    (its listener failed) FAILS at once; no report within LISTEN_WAIT_S FAILS. Both failures carry the probe dump."""
    if host.sock is None or (host.proc is not None and host.proc.poll() is not None):
        return
    t0, polls = time.monotonic(), 0
    while True:
        coop = host._send({"cmd": "get_coop"})
        polls += 1
        waited = int((time.monotonic() - t0) * 1000)
        if coop.get("onConnect") == 1 and coop.get("serverOwner") is True:
            line = {"key": key, "port": port, "host": host.name, "joiner": joiner.name, "waitedMs": waited,
                    "polls": polls}
            _port_file_event("listen_ready", **line)
            print("[harness-listen] " + json.dumps(line), flush=True)
            return
        if coop.get("onConnect") in (-3, -6) or coop.get("coopDialog") in (440, 560):
            why = "reported its lobby listener failed (onConnect %s, coopDialog %s)" % (
                coop.get("onConnect"), coop.get("coopDialog"))
            break
        if waited > LISTEN_WAIT_S * 1000:
            why = ("never reported its lobby listener open (get_coop onConnect 1 with serverOwner) within %s s"
                   % LISTEN_WAIT_S)
            break
        time.sleep(0.05)
    tops = {}
    for gc in (host, joiner):
        try:
            tops[gc.name] = gc._send({"cmd": "get_state"}).get("states", [])[-3:]
        except Exception as exc:
            tops[gc.name] = "%s: %s" % (type(exc).__name__, exc)
    dump = {"key": key, "port": port, "waitedMs": waited, "polls": polls,
            "hostCoop": {k: coop.get(k) for k in _JOIN_VIEW}, "top": tops}
    exc = RuntimeError("%s: join_tcp to :%s not sent - host %s %s: %s" % (
        joiner.name, port, host.name, why, json.dumps(dump, default=str)))
    if host.user_dir:
        _report_port_file_error("listen_wait_failed", exc, host.user_dir, **dump)
    raise exc


def _print_waiting_game(gc):
    """on a wait_for deadline, print one [harness-wait] line: the waiting game's screens and its open co-op dialog with
    its text. Read-only requests; never raises."""
    if gc.sock is None or (gc.proc is not None and gc.proc.poll() is not None):
        return
    try:
        view = {"screens": gc._send({"cmd": "get_state"}).get("states")}
        dialog = gc._send({"cmd": "coop_dialog_info"})
        view["dialog"] = {k: dialog.get(k) for k in ("code", "title")} if dialog.get("present") else None
    except Exception as exc:
        view = {"error": "%s: %s" % (type(exc).__name__, exc)}
    print("[harness-wait] " + json.dumps(dict(view, name=gc.name), default=str), flush=True)


def _print_crash_logs(gc, returncode):
    """a game that ended with a wrong exit code: print one [harness-crash] line per crash log that this lane's games
    wrote since that game started (the newest three), with the log's text (CI keeps no crash folder), or that there is
    none. Never raises."""
    if gc._spawned_at is None:
        return
    try:
        logs = [p for p in sorted(glob.glob(os.path.join(CRASH_DIR, "crash_*.log")))
                if os.path.getmtime(p) >= gc._spawned_at]
        for path in logs[-3:] or [None]:
            line = {"name": gc.name, "rc": returncode, "crashLog": path}
            if path:
                with open(path, encoding="utf-8", errors="replace") as f:
                    line["text"] = f.read(6000).splitlines()
            print("[harness-crash] " + json.dumps(line), flush=True)
    except Exception as exc:
        print("[harness-crash] %s: %s: %s" % (gc.name, type(exc).__name__, exc), flush=True)


def _print_pair_states():
    """on a wait_for deadline, print one [harness-join] line per running member of every coop pair
    this process joined: its get_coop connect fields and its top states. A client whose single connect failed shows
    coopDialog 16 (connectionTCP::updateCoopTask's onConnect == 0 branch). Read-only requests; never raises; the
    TimeoutError is unchanged."""
    for key, joiners in list(_COOP_JOINERS.items()):
        host = _COOP_HOSTS.get(key, (None,))[0]
        for role, gc in [("host", host)] + [("joiner", j) for j in joiners]:
            if gc is None or gc.sock is None or (gc.proc is not None and gc.proc.poll() is not None):
                continue
            try:
                coop = gc._send({"cmd": "get_coop"})
                view = {k: coop.get(k) for k in _JOIN_VIEW}
                view["top"] = gc._send({"cmd": "get_state"}).get("states", [])[-3:]
            except Exception as exc:
                view = {"error": "%s: %s" % (type(exc).__name__, exc)}
            print("[harness-join] " + json.dumps(dict(view, key=key, role=role, name=gc.name), default=str),
                  flush=True)


# MiniDumpWithHandleData | MiniDumpWithUnloadedModules | MiniDumpWithThreadInfo (dbghelp.h)
_HANG_DUMP_TYPE = 0x00000004 | 0x00000020 | 0x00001000


def _dump_hung_game_text(proc, name):
    """_dump_hung_game where there is no dbghelp: the stack of every thread as text, written by gdb. Without gdb (or when
    it may not attach) the name and the state of every thread. Never raises."""
    t0 = time.monotonic()
    path = os.path.join(TEMP_ROOT, "oxc-coop-port-diagnostics", "hang-%s-%d-%d.txt" % (name, proc.pid, time.time_ns()))
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        text = why = ""
        if shutil.which("gdb"):
            r = subprocess.run(["gdb", "-p", str(proc.pid), "-batch", "-nx", "-ex", "set pagination off",
                                "-ex", "thread apply all bt 40"], stdin=subprocess.DEVNULL, capture_output=True,
                               text=True, errors="replace", timeout=60)
            text, why = r.stdout, r.stderr[-300:]
        if "\nThread " not in text:
            text = "no stacks: %s\n" % (why or "gdb is not installed")
            for tid in sorted(os.listdir("/proc/%d/task" % proc.pid), key=int):
                with open("/proc/%d/task/%s/status" % (proc.pid, tid), encoding="utf-8", errors="replace") as f:
                    text += "\nThread %s: %s" % (tid, " ".join(f.read().split("\n")[:3]))
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return {"dump": path, "dumpBytes": os.path.getsize(path), "dumpMs": int((time.monotonic() - t0) * 1000)}
    except Exception as exc:
        return {"dumpError": "%s: %s" % (type(exc).__name__, exc)}


def _dump_hung_game(proc, name):
    """write a minidump of a game that did not exit 15 s after quit, before shutdown() kills it:
    System32 dbghelp.dll MiniDumpWriteDump through ctypes (every thread's stack and context, handles, modules) into
    the diagnostics dir, which make_user_dir never erases. Read it with the Windows SDK's cdb and that build's PDB,
    no symbol server: cdb -z <dump> -y <exe dir> -c "~*k 30; q". Uses the Popen's own process handle, never a pid
    lookup, so a reused pid is never dumped. Never raises: returns the dump path or why there is none."""
    if os.name != "nt":
        return _dump_hung_game_text(proc, name)
    handle = getattr(proc, "_handle", None)
    if handle is None:
        return {"dumpSkipped": "no Windows process handle"}
    try:
        path = os.path.join(TEMP_ROOT, "oxc-coop-port-diagnostics",
                            "hang-%s-%d-%d.dmp" % (name, proc.pid, time.time_ns()))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        dbghelp = ctypes.WinDLL(os.path.join(os.environ["SystemRoot"], "System32", "dbghelp.dll"),
                                use_last_error=True)
        write = dbghelp.MiniDumpWriteDump
        write.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD,
                          ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        write.restype = wintypes.BOOL
        t0 = time.monotonic()
        with open(path, "wb") as f:
            ok = write(int(handle), proc.pid, msvcrt.get_osfhandle(f.fileno()), _HANG_DUMP_TYPE, None, None, None)
            err = ctypes.get_last_error()
        ms = int((time.monotonic() - t0) * 1000)
        if not ok:
            return {"dump": path, "dumpError": "MiniDumpWriteDump failed: winerror %d" % err, "dumpMs": ms}
        return {"dump": path, "dumpBytes": os.path.getsize(path), "dumpMs": ms}
    except Exception as exc:
        return {"dumpError": "%s: %s" % (type(exc).__name__, exc)}


def _is_link(entry):
    """A symlink or a Windows junction (any reparse point), without following it."""
    if entry.is_symlink():
        return True
    try:
        attrs = entry.stat(follow_symlinks=False).st_file_attributes
    except (OSError, AttributeError):
        return False
    return bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def remove_links(root):
    """Unlink every symlink/junction under root WITHOUT descending into it.

    make_user_dir junctions mod folders (40K/ROSIGMA and the generated test mods)
    straight to their sources. Python 3.8+ shutil.rmtree already removes a
    junction without following it, but any other recursive delete (an older
    Python, PowerShell 5.1 Remove-Item -Recurse, a manual cleanup) can follow one
    into the real install. Taking the links out first makes every later
    recursive delete of the user dir safe."""
    if not os.path.isdir(root):
        return
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        for entry in entries:
            if _is_link(entry):
                try:
                    os.unlink(entry.path)
                except OSError:
                    os.rmdir(entry.path)  # a directory junction on some Pythons
            elif entry.is_dir(follow_symlinks=False):
                stack.append(entry.path)


def _unlink_keeping_attributes(path):
    """Delete one directory entry of a read-only file without changing the file.

    A hard link shares the read-only attribute with every other name of the same
    file, so clearing it to delete the user dir's link would also clear it on the
    real mod file. Windows 10 1809+ can delete a read-only entry as is
    (FILE_DISPOSITION_FLAG_IGNORE_READONLY_ATTRIBUTE); only this name goes."""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                     wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                                     wintypes.HANDLE)
    kernel32.SetFileInformationByHandle.restype = wintypes.BOOL
    kernel32.SetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.c_int,
                                                    wintypes.LPVOID, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    delete_access, share_all, open_existing = 0x00010000, 0x7, 3
    open_reparse_point = 0x00200000
    file_disposition_info_ex = 21
    # DELETE | POSIX_SEMANTICS | IGNORE_READONLY_ATTRIBUTE
    flags = wintypes.DWORD(0x1 | 0x2 | 0x10)
    handle = kernel32.CreateFileW(path, delete_access, share_all, None,
                                  open_existing, open_reparse_point, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not kernel32.SetFileInformationByHandle(handle, file_disposition_info_ex,
                                                   ctypes.byref(flags),
                                                   ctypes.sizeof(flags)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel32.CloseHandle(handle)


def _remove_readonly(func, path, exc_info):
    """shutil.rmtree onerror: remove a read-only entry of the harness's own tree.

    Some large Windows mods contain read-only files. A previous run may have
    staged them as hard links, which share the read-only attribute with the real
    mod file: such an entry is deleted without touching its attributes. Only an
    entry with no other name (a copy or a directory the harness made) is made
    writable first."""
    try:
        st = os.lstat(path)
        if stat.S_ISDIR(st.st_mode) or st.st_nlink <= 1:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        elif os.name == "nt":
            _unlink_keeping_attributes(path)
        else:
            raise exc_info[1]
    except OSError:
        raise exc_info[1]


# Boot options for a test that moves items onto soldiers on a base or craft inventory screen. When that screen opens,
# every soldier without a saved layout is handed starting gear from the base's items (BattlescapeGenerator::autoEquip),
# in an order taken from item pointers: it changes from boot to boot and differs between the host and the client.
# disableAutoEquip hands nothing out, so every soldier starts with empty slots on both machines. Do not use it in a
# boot whose battle needs armed soldiers: the battle's deployment hands out nothing either.
NO_AUTO_EQUIP = {"disableAutoEquip": True}


def make_user_dir(name, saves=(), mods=(), options=None):
    """Hermetic, isolated user folder: a freshly written options.cfg pinning
    the stock `xcom1` master (see HERMETIC_OPTIONS) with no external mods and
    no dependence on the machine's real config. `saves` are copied into the
    master's save subfolder (xcom1/).

    `mods` are paths to mod folders to install AND activate for this run. They are
    copied into <userdir>/mods/ - the user mod location; note that the shipped
    standard/ directory is a protected allowlist and silently rejects anything
    else ("Invalid standard mod '<name>', skipping."). Both machines in a co-op
    pair must get the SAME mods or their rulesets diverge.

    `options` is a dict of extra options.cfg keys spliced into HERMETIC_OPTIONS'
    `options:` block, e.g. {"battleXcomSpeed": 1}. Unlike the set_option command
    (which flips a value mid-test) these are in force from the instance's very
    first frame, and they are PER INSTANCE - a test can start the host slow and
    the client fast. Booleans are written as YAML true/false."""
    # Lane prefix: two runs on different slots must never share a user dir, since
    # this rmtree's `d` on entry (accidental concurrency would silently destroy
    # the other lane's run). Slot 0 is prefixed s0_ too, so every live instance
    # is tagged by lane in %TEMP%\oxc-coop-test — the marker the parallel runner
    # uses to identify its own processes and never touch a foreign session's.
    name = "s%d_%s" % (HARNESS_SLOT, name)
    d = os.path.join(TEST_ROOT, name)
    _port_file_event("user_dir_prepare", user_dir=d)
    if os.path.exists(d):
        removal = _port_file_event("user_dir_remove_begin", user_dir=d)
        try:
            remove_links(d)
            shutil.rmtree(d, onerror=_remove_readonly)
        except OSError as exc:
            _report_port_file_error("user_dir_remove_failed", exc, d)
            raise
        event = _port_file_event("user_dir_removed", user_dir=d, started=removal["wall"],
                                 started_monotonic=removal["monotonic"])
        print("[harness-port-file] " + json.dumps(event), flush=True)
    try:
        os.makedirs(os.path.join(d, "xcom1"))
    except OSError as exc:
        _report_port_file_error("user_dir_create_failed", exc, d)
        raise
    _port_file_event("user_dir_created", user_dir=d)
    # OXC_TEST_EXTRA_MOD (mod-loaded regression): a path - or an os.pathsep-
    # joined list of paths - to mod folder(s) appended to EVERY instance's mod set,
    # so any existing test can be run with an extra mod active without editing it.
    # The env is process-wide, so both machines in a pair get the same mods (their
    # rulesets must match). Used to prove the promoted battle-hash buckets do not
    # false-alarm when a battle script is loaded.
    env_mod = os.environ.get("OXC_TEST_EXTRA_MOD")
    if env_mod:
        mods = list(mods) + [p for p in env_mod.split(os.pathsep) if p]
    extra = ""
    for src in mods:
        folder_id = os.path.basename(os.path.normpath(src))
        mod_id = folder_id
        metadata = os.path.join(src, "metadata.yml")
        if os.path.isfile(metadata):
            with open(metadata, encoding="utf-8", errors="replace") as meta:
                for line in meta:
                    match = re.match(r"^\s*id:\s*[\"']?([^\"'#\s]+)", line)
                    if match:
                        mod_id = match.group(1)
                        break
        destination = os.path.join(d, "mods", folder_id)
        # Large total conversions (40K/ROSIGMA) are several gigabytes and are
        # read-only to the game. On Windows, expose the original directory via a
        # junction: unlike thousands of per-file hardlinks this cannot hit NTFS
        # link-count or TEMP quota limits after many test sessions.
        junction_created = False
        if os.name == "nt":
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            result = subprocess.run(
                ["cmd", "/c", "mklink", "/J", destination,
                 os.path.abspath(src)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                check=False)
            junction_created = result.returncode == 0

        # Non-Windows and unusual Windows filesystems retain the old hardlink
        # staging, falling back to copies only when a particular link fails. A
        # read-only file is copied: a hard link would share its attributes with
        # the real mod file, and removing the user dir has to clear them.
        def link_or_copy(source, destination):
            try:
                if not os.stat(source).st_mode & stat.S_IWRITE:
                    return shutil.copy2(source, destination)
                os.link(source, destination)
                return destination
            except OSError:
                return shutil.copy2(source, destination)
        if not junction_created:
            shutil.copytree(src, destination, copy_function=link_or_copy)
        extra += "  - active: true\n    id: " + mod_id + "\n"
    opts = HERMETIC_OPTIONS
    if extra:
        opts = opts.replace("options:\n", extra + "options:\n", 1)
    all_options = dict(options) if options else {}
    # A pass of the regression tests with coopGhostStepper OFF. None of the
    # regression tests know anything about coopGhostStepper, so this is the
    # mechanism for the OFF pass without editing any of them: a PYTHON-side
    # opt-in (not an OXC_* game-process env var) that forces the option off
    # in EVERY generated options.cfg, for this harness process only. A
    # caller's own explicit `options` dict entry still wins.
    if os.environ.get("COOP_GHOST_STEPPER_OFF") and "coopGhostStepper" not in all_options:
        all_options["coopGhostStepper"] = False
    if all_options:
        extra_opts = ""
        for key, value in all_options.items():
            if isinstance(value, bool):
                value = "true" if value else "false"
            extra_opts += "  %s: %s\n" % (key, value)
        opts = opts.replace("options:\n", "options:\n" + extra_opts, 1)
    with open(os.path.join(d, "options.cfg"), "w", encoding="utf-8") as f:
        f.write(opts)
    for save in saves:
        shutil.copy(save, os.path.join(d, "xcom1"))
    _port_file_event("user_dir_ready", user_dir=d)
    return d


def find_soldier(soldier_lists, name):
    for base in soldier_lists["bases"]:
        for s in base["soldiers"]:
            if name in s["name"]:
                return base, s
    return None, None


# ----- the machine's CPU load for EVIDENCE lines -----
# Tests record the machine's CPU load and any Wardogs* process (a game running beside the tests) beside their verdicts, to
# tell a load-inflated failure from a real one. A PowerShell Get-Counter costs 1.6-2.8 s a call (up to 10 s under load);
# cpu_load() reads the same source in-process: GetSystemTimes busy time
# over the window, which is '\Processor(_Total)\% Processor Time' (median 0.1 point apart on matched 2 s windows). A
# background thread samples every _CPU_SAMPLE_S from the first call on, so a call costs a process-list scan, not a wait.
_CPU_SAMPLE_S = 0.5
_cpu_series = deque(maxlen=64)   # (monotonic s, idle, kernel, user) in 100 ns units; kernel time includes idle time
_cpu_lock = threading.Lock()
_cpu_thread = []

if os.name == "nt":
    _GetSystemTimes = _kernel32.GetSystemTimes
    _GetSystemTimes.argtypes = (ctypes.POINTER(wintypes.FILETIME),) * 3
    _GetSystemTimes.restype = wintypes.BOOL

    class _ProcessEntry(ctypes.Structure):   # PROCESSENTRY32W
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    _CreateToolhelp32Snapshot = _kernel32.CreateToolhelp32Snapshot
    _CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    _CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _Process32FirstW = _kernel32.Process32FirstW
    _Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ProcessEntry))
    _Process32FirstW.restype = wintypes.BOOL
    _Process32NextW = _kernel32.Process32NextW
    _Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ProcessEntry))
    _Process32NextW.restype = wintypes.BOOL
    _TH32CS_SNAPPROCESS = 0x2

    def _system_times():
        idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not _GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None
        return (time.monotonic(),) + tuple((t.dwHighDateTime << 32) | t.dwLowDateTime for t in (idle, kernel, user))

    def _process_names(prefix):
        """Image names (no .exe) of the running processes whose name starts with `prefix`, any case (Get-Process -like)."""
        snap = _CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
        if snap is None or snap == _INVALID_HANDLE_VALUE:
            return []
        try:
            entry, names = _ProcessEntry(), []
            entry.dwSize = ctypes.sizeof(_ProcessEntry)
            ok = _Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                name = entry.szExeFile
                if name.lower().startswith(prefix.lower()):
                    names.append(name[:-4] if name.lower().endswith(".exe") else name)
                ok = _Process32NextW(snap, ctypes.byref(entry))
            return names
        finally:
            _CloseHandle(snap)

else:
    def _system_times():
        return (time.monotonic(),) + _proc_stat_times()

    def _process_names(prefix):
        names = []
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                with open("/proc/%s/comm" % pid, encoding="utf-8", errors="replace") as f:
                    names.append(f.read().strip())
            except OSError:
                pass
        return [n for n in names if n.lower().startswith(prefix.lower())]


def _cpu_sampler():
    while True:
        sample = _system_times()
        if sample:
            with _cpu_lock:
                _cpu_series.append(sample)
        time.sleep(_CPU_SAMPLE_S)


def cpu_load(window=2.0):
    """{"cpu": % of every core busy over about the last `window` s (None when unreadable), "wardogs": [the names of
    the running Wardogs* processes]}. The first call in a process starts the sampler and measures a 0.25 s window."""
    cpu = None
    try:
        if not _cpu_thread:
            first = _system_times()
            with _cpu_lock:
                _cpu_series.append(first)
            _cpu_thread.append(threading.Thread(target=_cpu_sampler, name="cpu-load-sampler", daemon=True))
            _cpu_thread[0].start()
            time.sleep(0.25)
        now = _system_times()
        with _cpu_lock:
            older = [s for s in _cpu_series if s and s[0] <= now[0] - window]
            base = older[-1] if older else _cpu_series[0]
        total = (now[2] - base[2]) + (now[3] - base[3])
        if total > 0:
            cpu = round(100.0 * (total - (now[1] - base[1])) / total, 1)
    except Exception:  # noqa: BLE001 - a diagnostic: unreadable is None, never a test failure
        pass
    try:
        wardogs = _process_names("Wardogs")
    except Exception:  # noqa: BLE001
        wardogs = []
    return {"cpu": cpu, "wardogs": wardogs}


def cpu_text(cpu, digits=1):
    """`cpu` as the old PowerShell probes printed it ([math]::Round(x, digits): '44.4', '44'); None stays None."""
    if cpu is None:
        return None
    v = round(cpu, digits)
    return "%d" % v if v == int(v) else "%.*f" % (digits, v)
