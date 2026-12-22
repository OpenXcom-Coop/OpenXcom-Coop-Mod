# Room service

A Cloudflare Worker that lists public co-op rooms and introduces a joining
player to the host. The two games then connect to each other. The service
never carries game traffic.

It runs on Cloudflare's free Workers plan (100,000 requests a day for the
whole account). The game does not use it yet: public rooms still go through
the rendezvous server.

## How a join works

1. The host creates a room and asks for joiners every few seconds (`poll`).
2. The joiner asks to join. The service checks the game version, the mods,
   the password and the free places, in that order. A refused joiner learns
   only the reason.
3. An accepted joiner gets the host's public key and, when the relay is on,
   relay credentials. It sends one offer: its network addresses.
4. The host gets the offer with its next poll and sends one answer. The
   joiner gets it with its next poll, and both connect.

So neither player's address leaves the service before the checks pass, and
then only the other player in that join gets it.

## Calls

Every call is a `POST` to `https://<worker>.<subdomain>.workers.dev<path>`
with a JSON body and a JSON answer. Status 200 means it worked.

| Path | Sent | Answer |
|---|---|---|
| `/v1/rooms/list` | optional filters `version`, `modHash` | `rooms`: each `roomId`, `name`, `hostName`, `region`, `campaign`, `players`, `maxPlayers`, `passwordRequired`, `salt`, `version`, `modHash` |
| `/v1/rooms/create` | `name`, `hostName`, `region`, `campaign`, `listed`, `maxPlayers` (2-4), `version`, `modHash`, `salt`, `passwordProof`, `hostKey` | `roomId`, `hostToken`, `pollMs` |
| `/v1/rooms/poll` | `hostToken` | `joins`: each `joinId`, `player`, `offer`, `joinerKey`; `pollMs` |
| `/v1/rooms/answer` | `hostToken`, `joinId`, `answer` | `{}` |
| `/v1/rooms/close` | `hostToken` | `{}` |
| `/v1/joins/create` | `roomId`, `player`, `version`, `modHash`, `passwordProof` | `joinId`, `joinToken`, `hostKey`, `hostName`, `pollMs`, `relay` |
| `/v1/joins/offer` | `joinToken`, `offer`, `joinerKey` | `{}` |
| `/v1/joins/poll` | `joinToken` | `waiting` and `pollMs`, or `answer` |
| `/v1/joins/close` | `joinToken` | `{}` |

- `version`, `modHash` and `hostKey` (32 bytes in base64) are required to
  create a room. `version` and `modHash` must be equal to join.
- `passwordProof` is what the game derives from the password and the room's
  `salt`. The password itself is never sent. Leave both out for a room
  without a password.
- `hostToken` and `joinToken` are secrets of the player who got them.
- `pollMs` is the time to wait before the next poll. The game follows it, so
  the service can slow hosts down on a busy day.
- `relay` is `null`, or `servers` (each `host`, `port`, UDP), `username`,
  `password` and `ttlSeconds`.
- An offer is repeated on every poll until the host answers it, and an
  answer on every poll of the joiner, so a lost reply loses nothing.

A room is gone when its host has not polled for 20 seconds. A joiner who
gives up calls `joins/close` to free its place. Otherwise the place is free
again after 20 seconds without a poll, or 60 seconds after the join began.

## Refusals

The answer is `{"error": "<code>"}`.

| Status | Code | Meaning |
|---|---|---|
| 403 | `incompatible_version`, `incompatible_mods` | The joiner's game or mods differ from the host's. |
| 403 | `wrong_password` | Also the answer when a password is needed and none was sent. |
| 429 | `too_many_tries` | Ten wrong passwords for this room within a minute. |
| 409 | `room_full` | No free place. |
| 404 | `room_not_found`, `join_not_found` | It is gone, or the token is wrong. |
| 409 | `already_offered` | This join already has an offer. |
| 503 | `too_many_rooms` | The service holds `MAX_ROOMS` rooms. |
| 429 | `slow_down` | Too many calls from one IP address in a minute: 180, or 20 that create a room or a join. |
| 400 | `bad_json`, `bad_field` | Not a JSON object, or the field named in `field` is missing or wrong. |
| 413, 405, 404 | `too_large`, `post_only`, `not_found` | Over 20 KiB, not a `POST`, or no such call. |

## What is stored

One Durable Object holds all rooms. Its storage keeps the rooms, two daily
counters and nothing about joins, so players' addresses are never stored.
Cloudflare's stored logs are off for the same reason.

## Deploying

Needs Node.js. From this folder:

```powershell
npx wrangler@4 login
npx wrangler@4 deploy
```

The relay stays off until these are done:

1. In the Cloudflare dashboard, create a TURN key under Realtime > TURN
   Server.
2. Store its two values: `npx wrangler@4 secret put TURN_KEY_ID` and
   `npx wrangler@4 secret put TURN_KEY_API_TOKEN`.
3. Set `RELAY_ENABLED` to `"true"` in `wrangler.toml` and deploy again.

`RELAY_PER_DAY` caps how many joins a day get relay credentials. It does not
cap the traffic each of them uses. All settings are in `wrangler.toml`.

## Checking

`py -3 check_local.py` runs the service under `wrangler dev` with a mock
relay API and checks every call, the refusals, the time limits, a restart
and the daily limits. It takes about 15 seconds and sends nothing outside
this computer.
