# Report relay

A Cloudflare Worker that takes reports from the game and posts them to
private Discord channels. Desync and crash reports go to one channel, each
with its file. Bug reports and feature requests go to a forum channel, one
post each. The Discord webhook URLs are stored as Cloudflare secrets, so
they never ship inside the game and players cannot use them to spam the
channels or delete the webhooks.

The relay runs on Cloudflare's free Workers plan (100,000 requests a day).

## Sending a desync or crash report

`POST https://<worker>.<subdomain>.workers.dev/report`

| Header | Value |
|---|---|
| `X-Report-Kind` | `desync`, `campaign-desync` or `crash` |
| `X-Game-Version` | the game version, for example `2.0.290.0-nightly` (letters, digits and `._+-`, up to 40 characters) |
| `X-Report-Id` | optional: the desync's id, 8-32 lowercase hex digits. Both players' reports of one desync carry the same id, and the Discord message shows it. |
| `Content-Type` | `application/zip` or `text/plain` |
| `Content-Length` | the file size in bytes (required) |

The request body is the report file itself, not a form. The relay streams
it to `DISCORD_WEBHOOK_URL` unread.

## Sending a bug report or feature request

Same URL. Kind `bug` with a zip, accepted by earlier versions of the relay,
is now refused with 415: a bug report uses this format.

| Header | Value |
|---|---|
| `X-Report-Kind` | `bug` or `feature` |
| `X-Game-Version` | as above |
| `Content-Type` | `application/x-oxc-feedback` |
| `X-Report-Parts` | the sizes of the body's parts in bytes, in order: `meta:<n>`, then 0-10 `png:<n>`, then `zip:<n>`. Every part is at least one byte. |
| `Content-Length` | the sum of the part sizes (required) |

The body is the parts back to back, with nothing between them:

- `meta`: UTF-8 JSON `{"description": "...", "contact": "...", "screens": [...]}`,
  at most 32 KiB. Write non-ASCII characters as UTF-8, not as `\u`
  escapes, so a full description fits. `description` needs a character
  that is not white space and has at most 4000 Unicode code points;
  `contact` (optional) at most 100. The relay does not use `screens`.
- `png`: the screenshots, at most `FEEDBACK_MAX_IMAGE_BYTES` together
  (`wrangler.toml`).
- `zip`: the report bundle, at most `MAX_UPLOAD_BYTES`.

The relay posts to `DISCORD_FEEDBACK_WEBHOOK_URL`, a webhook of a forum
channel, in two messages:

1. A new post. Its title is `Bug: ` or `Feature: ` and the description's
   first line that has text, without control characters and cut to 100
   characters (`Bug report` or `Feature request` when no line has text).
   It carries the forum tag from `FEEDBACK_TAG_BUG` or
   `FEEDBACK_TAG_FEATURE` when that secret is set, an embed with the
   description and the fields Contact and Game version, and the screenshots
   as `screen-01.png` and on, shown inline. If Discord refuses the post
   over the tag, the relay posts it again without one.
2. In the post's thread: the zip, as `<kind>-<version>-<time>.zip`.

The relay writes the message text itself and turns mentions off, so a
report cannot ping anyone.

## Answers

| Status | Meaning |
|---|---|
| 204 | Posted to Discord (for a bug report or feature request: the post and its zip). |
| 200 | `post created, bundle not attached`: the post exists but its zip could not be added. The relay tries to add a short note in the thread saying so. The report counts as sent. |
| 400, 411, 415 | Bad request: missing or wrong header, part sizes that do not add up, too many screenshots, an empty description, or an empty body. |
| 413 | Too large: a file over 20 MiB (`MAX_UPLOAD_BYTES`, Discord's limit per file), screenshots over `FEEDBACK_MAX_IMAGE_BYTES` together, a `meta` part over 32 KiB, or a message Discord refused for its size. |
| 429 | More than 10 reports from one IP address in a minute. Wait for `Retry-After` seconds. |
| 503 | Discord is rate limiting the relay (wait for `Retry-After`), or the webhook secret for that kind of report is not set. |
| 502 | Discord could not be reached or returned an error. |

## Deploying

Needs Node.js. From this folder:

```powershell
npx wrangler@4 login
npx wrangler@4 deploy
npx wrangler@4 secret put DISCORD_WEBHOOK_URL
npx wrangler@4 secret put DISCORD_FEEDBACK_WEBHOOK_URL
```

`secret put` asks for the webhook URL (Discord: channel settings >
Integrations > Webhooks > Copy Webhook URL). `DISCORD_WEBHOOK_URL` is the
desync and crash channel's webhook, `DISCORD_FEEDBACK_WEBHOOK_URL` the
forum channel's. To use a new webhook, run it again with the new URL. No
game release is needed.

Optional: `npx wrangler@4 secret put FEEDBACK_TAG_BUG` and
`FEEDBACK_TAG_FEATURE`, each the id of a forum tag (a number). Without them
posts have no tag, so the forum must not require one.

`npx wrangler@4 tail` shows live logs. Stored logs are off so Cloudflare
does not keep players' IP addresses and locations. Settings live in
`wrangler.toml`.

## Checking

`py -3 check_local.py` runs the relay under `wrangler dev` with a mock
Discord on 127.0.0.1 and checks every kind of report, the refusals and the
failure paths. It sends nothing outside this computer, and it ignores any
`.dev.vars` file.

`py -3 check_live.py https://<worker>.<subdomain>.workers.dev/report`
sends test reports through a deployed relay: a bug report with no
screenshots, a feature request with 10, and a search for the largest
screenshot total Discord accepts in one post. Every request it gets through
makes a real post whose description starts with `TEST:`; delete them
afterwards.
