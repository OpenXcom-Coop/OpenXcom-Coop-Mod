// Report relay: takes reports from the game and posts them to private
// Discord channels through webhooks. The webhook URLs stay Cloudflare
// secrets, so they never ship inside the game.
//
// Desync and crash reports are one file, streamed straight through to
// Discord without being parsed, which keeps the Worker inside the free
// plan's CPU budget.
//
// Bug reports and feature requests go to a Discord forum channel through a
// second webhook. The request body is a short JSON part, up to 10 PNG
// screenshots and the report zip, back to back, with their sizes in the
// X-Report-Parts header. The relay reads the JSON and the screenshots into
// memory and opens a forum post with them (message 1), then streams the zip
// unread into the post's thread (message 2).

const KINDS = {
	desync: "Desync report",
	"campaign-desync": "Campaign desync report",
	crash: "Crash report",
};

const FILE_TYPES = {
	"application/zip": "zip",
	"text/plain": "txt",
};

const FEEDBACK_KINDS = {
	bug: { prefix: "Bug", untitled: "Bug report", tagSecret: "FEEDBACK_TAG_BUG", color: 0xd9534f },
	feature: { prefix: "Feature", untitled: "Feature request", tagSecret: "FEEDBACK_TAG_FEATURE", color: 0x3b88c3 },
};

const FEEDBACK_TYPE = "application/x-oxc-feedback";
const MAX_SCREENSHOTS = 10;
const MAX_META_BYTES = 32 * 1024;
// Text limits in code points, as the game counts them.
const MAX_DESCRIPTION = 4000;
const MAX_CONTACT = 100;
const MAX_THREAD_NAME = 100;
const PARTS_RE = /^(meta|png|zip):(\d{1,10})$/;
const SNOWFLAKE_RE = /^\d{1,20}$/;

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

function gameVersion(request) {
	const raw = request.headers.get("X-Game-Version") || "";
	return VERSION_RE.test(raw) ? raw : "unknown";
}

function codePoints(text) {
	return [...text].length;
}

// "meta:<n>,png:<n>,...,zip:<n>": the JSON part first, up to 10 screenshots,
// the zip last, every part at least one byte. Null when it does not parse.
function parseParts(header) {
	const items = (header || "").split(",");
	if (items.length < 2 || items.length > MAX_SCREENSHOTS + 2) return null;
	const sizes = [];
	for (const [i, item] of items.entries()) {
		const m = PARTS_RE.exec(item.trim());
		const want = i === 0 ? "meta" : i === items.length - 1 ? "zip" : "png";
		if (!m || m[1] !== want || Number(m[2]) < 1) return null;
		sizes.push(Number(m[2]));
	}
	return { meta: sizes[0], images: sizes.slice(1, -1), zip: sizes[sizes.length - 1] };
}

// Reads exactly `size` bytes into one buffer. Each read gets a view of only
// the bytes still owed, so it never takes bytes of the next part.
// readAtLeast (a Workers extension of the BYOB reader) waits until the view
// is full, so a part costs one call instead of one per network chunk: a
// 2 MB screenshot would otherwise take dozens.
async function readExactly(reader, size) {
	let buffer = new ArrayBuffer(size);
	let filled = 0;
	while (filled < size) {
		const view = new Uint8Array(buffer, filled, size - filled);
		const { value, done } = await reader.readAtLeast(view.byteLength, view);
		if (done) throw new Error("report body ended early");
		buffer = value.buffer;
		filled += value.byteLength;
	}
	return new Uint8Array(buffer);
}

// "Bug: <first line with text>", without control characters, at most 100
// code points.
function threadName(description, info) {
	for (const line of description.split(/\r\n|\r|\n/)) {
		const text = line.replace(/\p{Cc}/gu, "").trim();
		if (text) return [...`${info.prefix}: ${text}`].slice(0, MAX_THREAD_NAME).join("").trimEnd();
	}
	return info.untitled;
}

// Posts a Discord multipart message: the JSON part, then one part per file.
// A file's data is a Uint8Array, or { stream, length } for bytes that are
// streamed through unread.
function postMultipart(target, payload, files) {
	const boundary = "oxcrelay" + crypto.randomUUID().replace(/-/g, "");
	const encoder = new TextEncoder();
	const chunks = [
		encoder.encode(
			`--${boundary}\r\n` +
				`Content-Disposition: form-data; name="payload_json"\r\n` +
				`Content-Type: application/json\r\n\r\n` +
				`${JSON.stringify(payload)}\r\n`
		),
	];
	files.forEach((file, i) => {
		chunks.push(
			encoder.encode(
				`--${boundary}\r\n` +
					`Content-Disposition: form-data; name="files[${i}]"; filename="${file.filename}"\r\n` +
					`Content-Type: ${file.type}\r\n\r\n`
			),
			file.data,
			encoder.encode("\r\n")
		);
	});
	chunks.push(encoder.encode(`--${boundary}--\r\n`));

	let total = 0;
	for (const chunk of chunks) total += chunk instanceof Uint8Array ? chunk.byteLength : chunk.length;
	// A FixedLengthStream gives the outgoing request a Content-Length.
	const { readable, writable } = new FixedLengthStream(total);
	const pump = (async () => {
		let writer = writable.getWriter();
		for (const chunk of chunks) {
			if (chunk instanceof Uint8Array) {
				await writer.write(chunk);
				continue;
			}
			writer.releaseLock();
			await chunk.stream.pipeTo(writable, { preventClose: true });
			writer = writable.getWriter();
		}
		await writer.close();
	})();
	pump.catch(() => {});

	return fetch(target, {
		method: "POST",
		headers: { "Content-Type": `multipart/form-data; boundary=${boundary}` },
		body: readable,
	});
}

// The answer for a Discord refusal of the message that carries the report.
async function discordFailure(discord) {
	const detail = await discord.text();
	console.log(`discord status ${discord.status}: ${detail.slice(0, 300)}`);
	if (discord.status === 429) {
		const retry = discord.headers.get("Retry-After") || "5";
		return reply(503, "Discord is rate limiting, try again later", { "Retry-After": retry });
	}
	if (discord.status === 413) return reply(413, "Discord refused the file size");
	return reply(502, `Discord returned ${discord.status}`);
}

// A bug report or feature request: a forum post with the description and
// screenshots, then the report zip in the post's thread.
async function relayFeedback(request, env, kind) {
	const info = FEEDBACK_KINDS[kind];
	const contentType = (request.headers.get("Content-Type") || "").split(";")[0].trim().toLowerCase();
	if (contentType !== FEEDBACK_TYPE) return reply(415, `Content-Type must be ${FEEDBACK_TYPE} for bug and feature reports`);

	const lengthHeader = request.headers.get("Content-Length");
	if (lengthHeader === null) return reply(411, "Content-Length required");
	const length = Number(lengthHeader);
	if (!Number.isSafeInteger(length) || length <= 0 || !request.body) return reply(400, "empty report");

	const parts = parseParts(request.headers.get("X-Report-Parts"));
	if (!parts) return reply(400, "X-Report-Parts must be meta:<bytes>, up to 10 png:<bytes>, then zip:<bytes>");
	let imageBytes = 0;
	for (const size of parts.images) imageBytes += size;
	if (parts.meta + imageBytes + parts.zip !== length) return reply(400, "X-Report-Parts sizes do not add up to Content-Length");
	if (parts.meta > MAX_META_BYTES) return reply(413, `report text larger than ${MAX_META_BYTES} bytes`);
	const maxImageBytes = Number(env.FEEDBACK_MAX_IMAGE_BYTES);
	if (imageBytes > maxImageBytes) return reply(413, `screenshots larger than ${maxImageBytes} bytes together`);
	const maxBytes = Number(env.MAX_UPLOAD_BYTES);
	if (parts.zip > maxBytes) return reply(413, `report larger than ${maxBytes} bytes`);

	// The text and the screenshots stay in memory: message 1 needs them, and
	// again if it has to be sent a second time without the tag.
	const reader = request.body.getReader({ mode: "byob" });
	const images = [];
	let metaBytes;
	try {
		metaBytes = await readExactly(reader, parts.meta);
		for (const size of parts.images) images.push(await readExactly(reader, size));
	} catch (err) {
		console.log(`reading the report failed: ${err}`);
		return reply(400, "report body ended early");
	}
	reader.releaseLock();

	let meta;
	try {
		meta = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(metaBytes));
	} catch {
		return reply(400, "report text is not UTF-8 JSON");
	}
	if (meta === null || typeof meta !== "object" || Array.isArray(meta)) return reply(400, "report text is not a JSON object");
	const description = meta.description;
	const contact = meta.contact ?? "";
	if (typeof description !== "string" || !/\S/.test(description)) return reply(400, "description is empty");
	if (codePoints(description) > MAX_DESCRIPTION) return reply(400, `description longer than ${MAX_DESCRIPTION} characters`);
	if (typeof contact !== "string") return reply(400, "contact is not text");
	if (codePoints(contact) > MAX_CONTACT) return reply(400, `contact longer than ${MAX_CONTACT} characters`);

	const version = gameVersion(request);
	const tag = env[info.tagSecret] || "";
	if (tag && !SNOWFLAKE_RE.test(tag)) console.log(`${info.tagSecret} is not a Discord id, posting without a tag`);
	const tagged = SNOWFLAKE_RE.test(tag);
	const shots = images.map((data, i) => ({ filename: `screen-${String(i + 1).padStart(2, "0")}.png`, type: "image/png", data }));
	const target = new URL(env.DISCORD_FEEDBACK_WEBHOOK_URL);
	target.searchParams.set("wait", "true");
	const post = (withTag) =>
		postMultipart(
			target,
			{
				thread_name: threadName(description, info),
				...(withTag ? { applied_tags: [tag] } : {}),
				embeds: [
					{
						description,
						color: info.color,
						fields: [
							{ name: "Contact", value: contact.trim() || "none given" },
							{ name: "Game version", value: version },
						],
					},
				],
				allowed_mentions: { parse: [] },
				attachments: shots.map((shot, i) => ({ id: i, filename: shot.filename })),
			},
			shots
		);

	let opened;
	try {
		opened = await post(tagged);
		// A tag id Discord does not know: post again without it.
		if (tagged && (opened.status === 400 || opened.status === 404)) {
			console.log(`discord refused the post with tag ${tag}: ${(await opened.text()).slice(0, 300)}`);
			opened = await post(false);
		}
	} catch (err) {
		console.log(`discord fetch failed: ${err}`);
		return reply(502, "could not reach Discord");
	}
	if (!opened.ok) return discordFailure(opened);

	// From here the report counts as sent: the post exists.
	let threadId = "";
	try {
		const message = await opened.json();
		threadId = SNOWFLAKE_RE.test(message.channel_id) ? message.channel_id : "";
	} catch {}
	if (!threadId) {
		console.log("discord returned no thread id for the post");
		return reply(200, "post created, bundle not attached");
	}

	const thread = new URL(target);
	thread.searchParams.set("thread_id", threadId);
	const filename = `${kind}-${version}-${timestamp()}.zip`;
	try {
		const bundle = await postMultipart(
			thread,
			{ content: "Report bundle", allowed_mentions: { parse: [] }, attachments: [{ id: 0, filename }] },
			[{ filename, type: "application/zip", data: { stream: request.body, length: parts.zip } }]
		);
		if (bundle.ok) {
			await bundle.body?.cancel();
			return reply(204);
		}
		console.log(`discord status ${bundle.status} for the bundle: ${(await bundle.text()).slice(0, 300)}`);
	} catch (err) {
		console.log(`bundle upload failed: ${err}`);
	}

	try {
		const note = await fetch(thread, {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({ content: "The report bundle could not be attached.", allowed_mentions: { parse: [] } }),
		});
		await note.body?.cancel();
	} catch {}
	return reply(200, "post created, bundle not attached");
}

export default {
	async fetch(request, env) {
		const url = new URL(request.url);
		if (url.pathname !== "/report") return reply(404, "not found");
		if (request.method !== "POST") return reply(405, "use POST", { Allow: "POST" });

		const kind = (request.headers.get("X-Report-Kind") || "").toLowerCase();
		const feedback = Object.hasOwn(FEEDBACK_KINDS, kind);
		if (!(feedback ? env.DISCORD_FEEDBACK_WEBHOOK_URL : env.DISCORD_WEBHOOK_URL)) return reply(503, "relay not configured");

		if (env.REPORT_LIMITER) {
			const ip = request.headers.get("CF-Connecting-IP") || "unknown";
			const { success } = await env.REPORT_LIMITER.limit({ key: ip });
			if (!success) return reply(429, "too many reports, try again later", { "Retry-After": "60" });
		}

		if (feedback) return relayFeedback(request, env, kind);
		if (!Object.hasOwn(KINDS, kind)) return reply(400, "X-Report-Kind must be desync, campaign-desync, crash, bug or feature");

		const contentType = (request.headers.get("Content-Type") || "").split(";")[0].trim().toLowerCase();
		const ext = FILE_TYPES[contentType];
		if (!ext) return reply(415, "Content-Type must be application/zip or text/plain");

		const lengthHeader = request.headers.get("Content-Length");
		if (lengthHeader === null) return reply(411, "Content-Length required");
		const length = Number(lengthHeader);
		const maxBytes = Number(env.MAX_UPLOAD_BYTES);
		if (!Number.isSafeInteger(length) || length <= 0 || !request.body) return reply(400, "empty report");
		if (length > maxBytes) return reply(413, `report larger than ${maxBytes} bytes`);

		const version = gameVersion(request);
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
