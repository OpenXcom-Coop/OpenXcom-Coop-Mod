# Room service

A Cloudflare Worker that lists public co-op rooms and introduces a joining
player to the host. The two games then connect to each other. When they
cannot, both connect to the service's relay, which passes the game's
messages on.

It runs on Cloudflare's free Workers plan (100,000 requests a day for the
whole account). The game does not use it yet: public rooms still go through
the rendezvous server.

## How a join works

1. The host creates a room and asks for joiners every few seconds (`poll`).
2. The joiner asks to join. The service checks the game version, the mods,
   the password and the free places, in that order. A refused joiner learns
   only the reason.
3. An accepted joiner gets the host's public key and a ticket for the relay.
   It sends one offer: its network addresses.
4. The host gets the offer and its own ticket with its next poll and sends
   one answer. The joiner gets it with its next poll, and both connect.
5. If they cannot connect directly, both open the relay with their tickets.

So neither player's address leaves the service before the checks pass, and
then only the other player in that join gets it.

## Calls

Every call is a `POST` to `https://<worker>.<subdomain>.workers.dev<path>`
with a JSON body and a JSON answer. Status 200 means it worked.

| Path | Sent | Answer |
|---|---|---|
| `/v1/rooms/list` | optional filters `version`, `modHash` | `rooms`: each `roomId`, `name`, `hostName`, `region`, `campaign`, `players`, `maxPlayers`, `passwordRequired`, `salt`, `version`, `modHash` |
| `/v1/rooms/create` | `name`, `hostName`, `region`, `campaign`, `listed`, `maxPlayers` (2-4), `version`, `modHash`, `salt`, `passwordProof`, `hostKey` | `roomId`, `hostToken`, `pollMs` |
| `/v1/rooms/poll` | `hostToken` | `joins`: each `joinId`, `player`, `offer`, `joinerKey`, `relay`; `pollMs` |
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
- `relay` is this player's ticket for the relay, or `null` when the relay is
  switched off or has used up its share of the day.
- An offer is repeated on every poll until the host answers it, and an
  answer on every poll of the joiner, so a lost reply loses nothing.

A room is gone when its host has not polled for 20 seconds. A joiner who
gives up calls `joins/close` to free its place. Otherwise the place is free
again after 20 seconds without a poll, or 60 seconds after the join began.

## The relay

`GET /v1/relay` opens a WebSocket. The ticket goes in the header
`Authorization: Bearer <ticket>`. It works for 24 hours after the join, so a
player who lost the connection can open the relay again.

- Every binary message goes to the other player unchanged and in order. The
  relay does not look into it, so the game must encrypt it. A message sent
  while the other player is away is dropped.
- The relay itself sends text: `{"partner":true}` when the other player is
  there, also each time it has connected again, and `{"partner":false}` when
  it has left. Both games start their exchange afresh at every
  `{"partner":true}`.
- The text `ping` is answered with `pong` and is free. Any other text is
  ignored, but counted.

| Close code | Reason | Meaning |
|---|---|---|
| 4000 | `replaced` | The same player connected again. |
| 4001 | `no_partner` | The other player was away for a minute. |
| 4002 | `too_many_messages` | Over 6,000 messages or 64 MiB from one pair in a minute. |
| 4003 | `daily_limit` | The day's requests are nearly gone. |
| 1009 | `too_large` | A message over 1 MiB. |

### What it costs

The free plan has 100,000 requests a day for the rooms and the relay
together. Cloudflare counts 20 messages that arrive at the relay as one
request. Messages that leave it, and the traffic, are free. A game that puts
what it has to say into one message per clock step sends about 22 a second,
both players together. That is 4,000 requests an hour.

- At 80,000 relay requests the relay takes no new pairs. Running games go on.
- At 95,000 requests in all, running games are ended too, so that the room
  list keeps working until the counters start again at midnight UTC.

If Cloudflare turns out to count each message on the free plan, set
`RELAY_MESSAGES_PER_REQUEST` to `"1"`.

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
| 403 | `bad_ticket` | The relay ticket is wrong or too old. |
| 503 | `relay_full` | The relay has used up its share of the day. |
| 426 | `websocket_only` | `/v1/relay` was called without a WebSocket upgrade. |
| 429 | `slow_down` | Too many calls from one IP address in a minute: 180, or 20 that create a room or a join or open the relay. |
| 400 | `bad_json`, `bad_field` | Not a JSON object, or the field named in `field` is missing or wrong. |
| 413, 405, 404 | `too_large`, `post_only`, `not_found` | Over 20 KiB, not a `POST`, or no such call. |

## What is stored

One Durable Object holds all rooms. Its storage keeps the rooms, two daily
counters, the key that signs the relay's tickets and nothing about joins, so
players' addresses are never stored. Cloudflare's stored logs are off for
the same reason. Each pair on the relay has an object of its own, which
stores none of the messages.

## Deploying

Needs Node.js. From this folder:

```powershell
npx wrangler@4 login
npx wrangler@4 deploy
```

There is nothing else to set up. All settings are in `wrangler.toml`.
`RELAY_ENABLED = "false"` switches the relay off for new pairs.

## Checking

`py -3 check_local.py` runs the service under `wrangler dev` and checks every
call, the refusals, the time limits, a restart, the relay and the daily
limits. It takes less than a minute and sends nothing outside this computer.
