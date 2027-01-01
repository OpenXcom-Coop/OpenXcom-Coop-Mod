# libjuice

[libjuice](https://github.com/paullouisageneau/libjuice) 1.7.6 (commit
`9924b454794e`), licensed under the Mozilla Public License 2.0 (`LICENSE`).
It finds a direct network path between two players behind home routers (ICE)
and falls back to a relay (TURN).

`src` and `include` are copies of the upstream folders. `CMakeLists.txt`,
`src/win_compat.c` and `src/win_compat.h` are ours.

## Changes to the upstream files

All of them are for Windows XP, which lacks some calls that libjuice uses.
They apply on every Windows version, so all Windows builds run the same code.

| File | Change |
|---|---|
| `src/socket.h` | `poll` is `juice_poll()`, made with `select()`, in place of `WSAPoll()`. `getaddrinfo` is `juice_getaddrinfo()`, which tries again without two newer flags when they are refused. |
| `src/random.c` | `RtlGenRandom()` in place of `BCryptGenRandom()`. |
| `src/log.c` | `localtime()` in place of `localtime_s()`. |
| `src/udp.c` | Where one socket cannot serve both IPv6 and IPv4, the IPv4 one is used. |

Both builds set `JUICE_DISABLE_CONSENT_FRESHNESS=1`, an option of libjuice. Without
it an agent stops sending for good when its checks get no answer for 30
seconds. On a full line they are lost by chance while the game's packets still
arrive, and the game decides itself when the other player is gone.

To update libjuice, copy the two upstream folders again and repeat these
changes. A new source file also needs a line in `CMakeLists.txt` here and in
`src/OpenXcom.2010.vcxproj`.

`tools/ice_check` checks the result on each platform.
