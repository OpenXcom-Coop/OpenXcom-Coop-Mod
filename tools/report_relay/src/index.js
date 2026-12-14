// Report relay: takes one report file from the game and posts it to a
// private Discord channel through a webhook. The webhook URL stays a
// Cloudflare secret, so it never ships inside the game.
//
// The file body is streamed straight through to Discord without being
// parsed, which keeps the Worker inside the free plan's CPU budget.

const KINDS = {
	desync: "Desync report",
	"campaign-desync": "Campaign desync report",
	crash: "Crash report",
	bug: "Bug report",
};

const FILE_TYPES = {
	"application/zip": "zip",
	"text/plain": "txt",
};

const VERSION_RE = /^[0-9A-Za-z._+-]{1,40}$/;
// The desync's id: both players' reports of one desync carry the same one.
const REPORT_ID_RE = /^[0-9a-f]{8,32}$/;

function reply(status, text, extraHeaders) {
	return new Response(text ? text + "\n" : null, {
		status,
		headers: { "Content-Type": "text/plain; charset=utf-8", ...extraHeaders },
	});
}

function timestamp() {
	// 2026-12-14T10:15:00.000Z -> 20261214T101500Z
	return new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
}

export default {
	async fetch(request, env) {
		const url = new URL(request.url);
		if (url.pathname !== "/report") return reply(404, "not found");
		if (request.method !== "POST") return reply(405, "use POST", { Allow: "POST" });

		if (!env.DISCORD_WEBHOOK_URL) return reply(503, "relay not configured");

		if (env.REPORT_LIMITER) {
			const ip = request.headers.get("CF-Connecting-IP") || "unknown";
			const { success } = await env.REPORT_LIMITER.limit({ key: ip });
			if (!success) return reply(429, "too many reports, try again later", { "Retry-After": "60" });
		}

		const kind = (request.headers.get("X-Report-Kind") || "").toLowerCase();
		if (!Object.hasOwn(KINDS, kind)) return reply(400, "X-Report-Kind must be desync, campaign-desync, crash or bug");

		const contentType = (request.headers.get("Content-Type") || "").split(";")[0].trim().toLowerCase();
		const ext = FILE_TYPES[contentType];
		if (!ext) return reply(415, "Content-Type must be application/zip or text/plain");

		const lengthHeader = request.headers.get("Content-Length");
		if (lengthHeader === null) return reply(411, "Content-Length required");
		const length = Number(lengthHeader);
		const maxBytes = Number(env.MAX_UPLOAD_BYTES);
		if (!Number.isSafeInteger(length) || length <= 0 || !request.body) return reply(400, "empty report");
		if (length > maxBytes) return reply(413, `report larger than ${maxBytes} bytes`);

		const rawVersion = request.headers.get("X-Game-Version") || "";
		const version = VERSION_RE.test(rawVersion) ? rawVersion : "unknown";
		const rawId = (request.headers.get("X-Report-Id") || "").toLowerCase();
		const reportId = REPORT_ID_RE.test(rawId) ? rawId : "";
		const filename = `${kind}-${version}-${timestamp()}${reportId ? "-" + reportId : ""}.${ext}`;

		// Discord multipart message: one JSON part for the text, one file part.
		// Mentions are switched off so a report can never ping anyone.
		const payload = JSON.stringify({
			content: `**${KINDS[kind]}** from version \`${version}\`` + (reportId ? `, desync id \`${reportId}\`` : ""),
			allowed_mentions: { parse: [] },
			attachments: [{ id: 0, filename }],
		});
		const boundary = "oxcrelay" + crypto.randomUUID().replace(/-/g, "");
		const encoder = new TextEncoder();
		const head = encoder.encode(
			`--${boundary}\r\n` +
				`Content-Disposition: form-data; name="payload_json"\r\n` +
				`Content-Type: application/json\r\n\r\n` +
				`${payload}\r\n` +
				`--${boundary}\r\n` +
				`Content-Disposition: form-data; name="files[0]"; filename="${filename}"\r\n` +
				`Content-Type: ${contentType}\r\n\r\n`
		);
		const tail = encoder.encode(`\r\n--${boundary}--\r\n`);

		// A FixedLengthStream gives the outgoing request a Content-Length.
		const { readable, writable } = new FixedLengthStream(head.byteLength + length + tail.byteLength);
		const pump = (async () => {
			const first = writable.getWriter();
			await first.write(head);
			first.releaseLock();
			await request.body.pipeTo(writable, { preventClose: true });
			const last = writable.getWriter();
			await last.write(tail);
			await last.close();
		})();
		pump.catch(() => {});

		const target = new URL(env.DISCORD_WEBHOOK_URL);
		target.searchParams.set("wait", "true");

		let discord;
		try {
			discord = await fetch(target, {
				method: "POST",
				headers: { "Content-Type": `multipart/form-data; boundary=${boundary}` },
				body: readable,
			});
		} catch (err) {
			console.log(`discord fetch failed: ${err}`);
			return reply(502, "could not reach Discord");
		}

		if (discord.ok) {
			await discord.body?.cancel();
			return reply(204);
		}

		const detail = await discord.text();
		console.log(`discord status ${discord.status}: ${detail.slice(0, 300)}`);
		if (discord.status === 429) {
			const retry = discord.headers.get("Retry-After") || "5";
			return reply(503, "Discord is rate limiting, try again later", { "Retry-After": retry });
		}
		if (discord.status === 413) return reply(413, "Discord refused the file size");
		return reply(502, `Discord returned ${discord.status}`);
	},
};
