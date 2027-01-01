# Room service

A Cloudflare Worker that lists public co-op rooms and introduces a joining
player to the host. The two games then connect to each other. When they
cannot, both connect to the service's relay, which passes the game's
messages on.

It runs on Cloudflare's free Workers plan (100,000 requests a day for the
whole account). The game uses it when its `rendezvous.json` names it, see
[Using it in the game](#using-it-in-the-game). The releases do not yet:
their public rooms still go through the rendezvous server.

## How a join works

1. The host creates a room and asks for joiners (`poll`). The service holds
   the question open until somebody joins.
2. The joiner asks to join. The service checks the game version, the mods,
   the password and the free places, in that order. A refused joiner learns
   only the reason.
3. An accepted joiner gets the host's public key and a ticket for the relay.
   It sends one offer: its network addresses.
4. The host gets the offer and its own ticket with its next poll and sends
   one answer. The joiner gets it with its next poll, and both connect.
5. If they cannot connect directly, both open the relay with their tickets.
6. The host says that the player is there (`arrived`) and how many players it
   has now. The room stays open for the next one, up to four players.

Several players can be on their way at the same time. The host may also refuse
one (`refuse`), for example because the name is already in use. That happens
before it sends an answer, so a refused player never learns the host's address.

So neither player's address leaves the service before the checks pass, and
then only the other player in that join gets it.

## Calls

Every call is a `POST` to `https://<worker>.<subdomain>.workers.dev<path>`
with a JSON body and a JSON answer. Status 200 means it worked.

| Path | Sent | Answer |
|---|---|---|
| `/v1/rooms/list` | optional filters `version`, `modHash` | `rooms`: each `roomId`, `name`, `hostName`, `region`, `campaign`, `players`, `maxPlayers`, `passwordRequired`, `salt`, `version`, `modHash`, and `running` when the game already runs |
| `/v1/rooms/create` | `name`, `hostName`, `region`, `campaign`, `listed`, `maxPlayers` (2-4), `players`, `running`, `version`, `modHash`, `salt`, `passwordProof`, `hostKey`, `attempt` | `roomId`, `hostToken`, `pollMs` |
| `/v1/rooms/poll` | `hostToken`, `wait`, `players`, `running` | `joins`: each `joinId`, `player`, `offer`, `joinerKey`, `relay`; `pollMs` |
| `/v1/rooms/answer` | `hostToken`, `joinId`, `answer` | `{}` |
| `/v1/rooms/arrived` | `hostToken`, `joinId`, `players`, `direct` | `{}` |
| `/v1/rooms/refuse` | `hostToken`, `joinId`, `reason` | `{}` |
| `/v1/rooms/connected` | `hostToken`, `joinId` | `{}` |
| `/v1/rooms/drop` | `hostToken`, `joinId` | `{}` |
| `/v1/rooms/close` | `hostToken` | `{}` |
| `/v1/joins/create` | `roomId`, `player`, `version`, `modHash`, `passwordProof`, `attempt` | `joinId`, `joinToken`, `hostKey`, `hostName`, `pollMs`, `relay` |
| `/v1/joins/offer` | `joinToken`, `offer`, `joinerKey` | `{}` |
| `/v1/joins/poll` | `joinToken`, `wait` | `waiting` and `pollMs`, or `answer` |
| `/v1/joins/close` | `joinToken` | `{}` |
| `/v1/key` | nothing | `key`: the service's public key, in base64 |

- `version`, `modHash` and `hostKey` (32 bytes in base64) are required to
  create a room. `version` and `modHash` must be equal to join.
- `passwordProof` is what the game derives from the password and the room's
  `salt`. The password itself is never sent. Leave both out for a room
  without a password.
- `hostToken` and `joinToken` are secrets of the player who got them.
- With `wait` set to `true`, a poll that has no news is held for up to 20
  seconds and is answered the moment there is some. A newer poll of the same
  player ends the older one. Without `wait` it is answered at once.
- `attempt` is a text the game chooses for one try. A create call that is
  repeated with the same one, because its answer got lost, gets the same room
  or join again.
- `modHash` is the game's whole mod list. `wrong_password` comes with the
  room's `salt` when no password was sent.
- `players` (1 to 4) is how many players the host has, itself included. A
  room's free places are `maxPlayers` minus these and minus the joins that are
  on their way. The service keeps the last number it got. A host sends it when
  it opens the room, with `rooms/arrived`, and with a poll after a player left.
  Such a room stays in the list when it is full, and a joiner gets `room_full`.
- A host that never sends `players` is one that closes its room when a player
  arrives. For it only the joins count, and it says `rooms/connected` for a
  direct connection. Older games do that, and nothing changes for them.
- `rooms/arrived` ends the join. `direct` is `true` when the relay is not used,
  for the daily totals. It may be repeated when its answer got lost.
- `rooms/refuse` works until the host has sent its answer. `reason` is a word of
  small letters and `_` that the service passes on. The joiner's poll is then
  answered with status 409, `refused` and this `reason`.
- `rooms/drop` is for a joiner that got an answer and never arrived. Its
  place is free again.
- `pollMs` is the time to wait before the next poll. The game follows it, so
  the service can slow hosts down on a busy day.
- `relay` is this player's ticket for the relay, or `null` when the relay is
  switched off or has used up its share of the day.
- An offer is repeated on every poll until the host answers it, and an
  answer on every poll of the joiner, so a lost reply loses nothing.

A room is gone when its host has not polled for 30 seconds. A joiner who
gives up calls `joins/close` to free its place. Otherwise the place is free
again after 30 seconds without a poll, or 60 seconds after the join began.

## Windows XP

Windows XP's secure connections are too old for Cloudflare, so the game
cannot call the service over `https` there. It calls the same paths over
plain `http` instead and seals each call (`src/sealed.js`):

- The body, with the content type `application/x-openxcom-sealed`, is a new
  X25519 public key (32 bytes), a nonce (12) and the JSON fields, encrypted
  with ChaCha20-Poly1305 for the service's public key.
- The answer has status 200 and the same content type. It is a nonce and the
  encrypted `{"status": ..., "body": ...}`, which only that game can read.

So nobody on the way can read or change a call or an answer. The relay's
ticket is the exception, on every system: the game opens the relay without
`https`, so somebody on the way could use the ticket to disrupt that one
game. They cannot read or change it, because the game encrypts its messages.

The game takes the key from its `rendezvous.json` and never from the
service, because over plain `http` anybody could answer. The service makes
its key pair on its first start and keeps it in its storage, together with
the relay's key. Deploying again does not change it. To read the public key:

```powershell
Invoke-RestMethod -Method Post -ContentType application/json -Body '{}' https://<worker>.<subdomain>.workers.dev/v1/key
```

A service that loses its storage gets a new key. Then games on Windows XP
need a new `rendezvous.json`, and other games notice nothing.

## Using it in the game

The room service is one more entry in the game's `rendezvous.json`:

```json
{
  "servers": [
    {
      "name": "Room service",
      "kind": "rooms",
      "url": "https://<worker>.<subdomain>.workers.dev",
      "stun": "stun.cloudflare.com:3478",
      "key": "<the service's public key>"
    }
  ]
}
```

`stun` is the server that tells a player its public address. `key` is what
Windows XP needs (see above). Without it, public rooms do not work there. The
game's side is `src/CoopMod/connectionUDP/room_service_client.cpp`. It
connects the players directly. When that takes too long, both games also open
the relay (`relay_link.cpp`), and the first path that works carries the game.

A game that the test harness started contacts a room service on this machine
only. The co-op tests use a stand-in, `tools/coop_test/room_service_stub.py`.

`tools/room_check` is a small program that opens and joins a room with the
game's code. CI runs it against the stand-in on Windows, Linux and macOS. The
Windows XP version is built there too (artifact `checks-winxp`), to be run by
hand.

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

## Daily totals

The service keeps one row per UTC day, for good:

- rooms opened (campaign, single battle) and the most open at once
- joins accepted, and joins refused by reason. A game with four players has
  three joins
- players connected directly, as the host's game reports them
- players that used the relay, the hours played on it and its messages. A pair
  counts once both players are there for 5 seconds (`RELAY_BEGAN_MS`), so a
  relay that was opened only in case it is needed is not a game
- the game versions that opened rooms
- the requests used

They are totals only, without names or addresses. A game that lost its
direct connection and is joined again counts again. LAN games, joins by IP
address and hotseat never reach the service, so they are not in the totals.

A little after midnight UTC the service posts the day before to Discord,
unless nobody played. It also warns, once a day, when more than half of the
day's requests are used. Both need a webhook:

```powershell
npx wrangler@4 secret put DISCORD_USAGE_WEBHOOK_URL
```

It asks for the webhook's URL (Discord: channel settings > Integrations >
Webhooks > Copy Webhook URL). Without it the totals are still kept, and the
last week's are posted once it is there.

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
| 409 | `refused` | The host does not let this player in. `reason` says why. |
| 503 | `too_many_rooms` | The service holds `MAX_ROOMS` rooms. |
| 403 | `bad_ticket` | The relay ticket is wrong or too old. |
| 503 | `relay_full` | The relay has used up its share of the day. |
| 426 | `websocket_only` | `/v1/relay` was called without a WebSocket upgrade. |
| 429 | `slow_down` | Too many calls from one IP address in a minute: 180, or 20 that create a room or a join or open the relay. |
| 400 | `bad_json`, `bad_field` | Not a JSON object, or the field named in `field` is missing or wrong. |
| 400 | `bad_seal` | A sealed call that was made for another key or path, or was changed on the way. This answer is not sealed. |
| 413, 405, 404 | `too_large`, `post_only`, `not_found` | Over 20 KiB, not a `POST`, or no such call. |

## What is stored

One Durable Object holds all rooms. Its storage keeps the rooms with their
number of players, the daily
totals, the key that signs the relay's tickets, the private key for sealed
calls and nothing about joins, so players' addresses are never stored.
Cloudflare's stored logs are off for the same reason. Each pair on the relay
has an object of its own, which stores none of the messages.

## Deploying

Needs Node.js. From this folder:

```powershell
npx wrangler@4 login
npx wrangler@4 deploy --env=""
```

`--env=""` means the service at the top of `wrangler.toml`. The file describes
the same service a second time as `four`, with its own name, rooms, relay and
key. `npx wrangler@4 deploy --env four` puts a new version online there and
leaves the one that players use alone. The two share the day's free requests
without knowing of each other, so the second one has lower limits. Its webhook
is set with `secret put ... --env four`.

Nothing else has to be set up. All settings are in `wrangler.toml`.
`RELAY_ENABLED = "false"` switches the relay off for new pairs.

## Checking

`py -3 check_local.py` runs the service under `wrangler dev` and checks every
call, the refusals, the time limits, a restart, the relay, the daily limits
and totals, and the Discord messages against a mock webhook. `--env four`
checks it with the settings of the second service.
It takes less than a minute and sends nothing outside this computer.
