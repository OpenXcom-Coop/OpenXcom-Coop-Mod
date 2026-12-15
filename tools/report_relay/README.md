# Report relay

A Cloudflare Worker that takes desync, crash and bug reports from the game
and posts each one, with its file, to a private Discord channel. The Discord
webhook URL is stored as a Cloudflare secret, so it never ships inside the
game and players cannot use it to spam the channel or delete the webhook.

The relay runs on Cloudflare's free Workers plan (100,000 requests a day).

## Sending a report

`POST https://<worker>.<subdomain>.workers.dev/report`

| Header | Value |
|---|---|
| `X-Report-Kind` | `desync`, `campaign-desync`, `crash` or `bug` |
| `X-Game-Version` | the game version, for example `2.0.290.0-nightly` (letters, digits and `._+-`, up to 40 characters) |
| `X-Report-Id` | optional: the desync's id, 8-32 lowercase hex digits. Both players' reports of one desync carry the same id, and the Discord message shows it. |
| `Content-Type` | `application/zip` or `text/plain` |
| `Content-Length` | the file size in bytes (required) |

The request body is the report file itself, not a form.

| Status | Meaning |
|---|---|
| 204 | Posted to Discord. |
| 400, 411, 415 | Bad request: missing or wrong header, or an empty body. |
| 413 | File larger than 20 MiB (`MAX_UPLOAD_BYTES`), Discord's limit per file. |
| 429 | More than 5 reports from one IP address in a minute. Wait for `Retry-After` seconds. |
| 503 | Discord is rate limiting the relay (wait for `Retry-After`), or the webhook secret is not set. |
| 502 | Discord could not be reached or returned an error. |

The relay writes the Discord message text itself and turns mentions off, so
a report cannot ping anyone.

## Deploying

Needs Node.js. From this folder:

```powershell
npx wrangler@4 login
npx wrangler@4 deploy
npx wrangler@4 secret put DISCORD_WEBHOOK_URL
```

`secret put` asks for the webhook URL (Discord: channel settings >
Integrations > Webhooks > Copy Webhook URL). To use a new webhook, run it
again with the new URL. No game release is needed.

`npx wrangler@4 tail` shows live logs. Stored logs are off so Cloudflare
does not keep players' IP addresses and locations. Settings live in
`wrangler.toml`.
