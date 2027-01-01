// Room service: lists public co-op rooms, introduces a joining player to the
// host, and lets the two into the relay (relay.js) when they cannot connect
// directly.
//
// Every call is a POST with a JSON body (see README.md), except the relay's
// WebSocket. A game without HTTPS encrypts the body (sealed.js). The Worker checks the request and passes it to one Durable
// Object that holds every room. There is exactly one such object: the free
// plan's run time covers one that is awake all day, not two.
//
// Rooms are kept in memory and written to the object's storage, so they
// survive a restart. Joins stay in memory only. They last a minute at most,
// and the offers and answers in them carry players' network addresses, which
// are never written to storage.

import { createHmac } from "node:crypto";
import { DurableObject } from "cloudflare:workers";
import { SEALED_TYPE, Seal, newPrivateKey } from "./sealed.js";
import { DailyTotals, countVersion, postToDiscord, summaryText, warningText, wasPlayed } from "./totals.js";

export { Relay } from "./relay.js";

const MAX_BODY_BYTES = 20 * 1024;
const MAX_LISTED = 128;
const MAX_PLAYERS = 4;

const KEY_RE = /^[A-Za-z0-9+/_-]{43}=?$/; // 32 bytes in base64
const SECRET_RE = /^[A-Za-z0-9+/_=-]{1,128}$/;
const TOKEN_RE = /^[A-Za-z0-9_.-]{1,128}$/;
const ID_RE = /^[A-Za-z0-9_-]{1,32}$/;
const REASON_RE = /^[a-z_]{1,32}$/;
const BEARER_RE = /^Bearer ([A-Za-z0-9_.-]{1,200})$/;

class BadField extends Error {}

// ------------------------------------------------------------- input fields

const match = (re) => (value) => {
	if (typeof value !== "string" || !re.test(value)) throw new BadField();
	return value;
};
const optional = (check, fallback) => (value) => (value === undefined || value === "" ? fallback : check(value));

// A name shown to players: control characters removed, cut to `max` code points.
const shown = (max, fallback) => (value) => {
	if (value === undefined) return fallback;
	if (typeof value !== "string") throw new BadField();
	const clean = [...value.replace(/\p{Cc}/gu, "")].slice(0, max).join("").trim();
	return clean || fallback;
};
// Text that is compared or passed on as it is: refused when too long, never cut.
const exact = (max) => (value) => {
	if (typeof value !== "string" || !value || value.length > max) throw new BadField();
	return value;
};
const flag = (fallback) => (value) => {
	if (value === undefined) return fallback;
	if (typeof value !== "boolean") throw new BadField();
	return value;
};
const playerCount = (value) => {
	if (value === undefined) return 2;
	if (!Number.isInteger(value) || value < 2 || value > MAX_PLAYERS) throw new BadField();
	return value;
};
// How many players a host has, itself included. A host that does not count them sends nothing.
const playersNow = (value) => {
	if (!Number.isInteger(value) || value < 1 || value > MAX_PLAYERS) throw new BadField();
	return value;
};

const version = exact(64);
const modHash = exact(8 * 1024); // the game sends its whole mod list, "id:version;" for each mod
const description = exact(8 * 1024); // a connection offer or answer
const token = match(TOKEN_RE);
// Chosen by the game for one attempt. A call repeated with it, because the
// first answer got lost, gets the same room or join again and makes no second one.
const attempt = optional(match(ID_RE), "");

// path -> the object's method, its fields, and whether it creates something
const CALLS = {
	"/v1/rooms/list": {
		method: "listRooms",
		fields: { version: optional(version, ""), modHash: optional(modHash, "") },
	},
	"/v1/rooms/create": {
		method: "createRoom",
		creates: true,
		fields: {
			name: shown(48, "Game"),
			hostName: shown(32, "Host"),
			region: shown(32, ""),
			campaign: flag(false),
			listed: flag(true),
			maxPlayers: playerCount,
			players: optional(playersNow, undefined),
			running: flag(false),
			version,
			modHash,
			salt: optional(match(SECRET_RE), ""),
			passwordProof: optional(match(SECRET_RE), ""),
			hostKey: match(KEY_RE),
			attempt,
		},
	},
	"/v1/rooms/poll": {
		method: "pollRoom",
		fields: { hostToken: token, wait: flag(false), players: optional(playersNow, undefined), running: flag(undefined) },
	},
	"/v1/rooms/answer": {
		method: "answerJoin",
		fields: { hostToken: token, joinId: match(ID_RE), answer: description },
	},
	"/v1/rooms/arrived": {
		method: "arrived",
		fields: { hostToken: token, joinId: match(ID_RE), players: playersNow, direct: flag(false) },
	},
	"/v1/rooms/refuse": {
		method: "refuseJoin",
		fields: { hostToken: token, joinId: match(ID_RE), reason: match(REASON_RE) },
	},
	"/v1/rooms/connected": { method: "connectedDirectly", fields: { hostToken: token, joinId: match(ID_RE) } },
	"/v1/rooms/drop": { method: "dropJoin", fields: { hostToken: token, joinId: match(ID_RE) } },
	"/v1/rooms/close": { method: "closeRoom", fields: { hostToken: token } },
	"/v1/joins/create": {
		method: "createJoin",
		creates: true,
		fields: {
			roomId: match(ID_RE),
			player: shown(32, "Player"),
			version,
			modHash,
			passwordProof: optional(match(SECRET_RE), ""),
			attempt,
		},
	},
	"/v1/joins/offer": {
		method: "offerJoin",
		fields: { joinToken: token, offer: description, joinerKey: match(KEY_RE) },
	},
	"/v1/joins/poll": { method: "pollJoin", fields: { joinToken: token, wait: flag(false) } },
	"/v1/joins/close": { method: "closeJoin", fields: { joinToken: token } },
	"/v1/key": { method: "publicKey", fields: {} },
};

// ------------------------------------------------------------------- Worker

function reply(status, body, extraHeaders) {
	return new Response(JSON.stringify(body), {
		status,
		headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", ...extraHeaders },
	});
}

const refuse = (status, error, extra) => ({ status, body: { error, ...extra } });

function readFields(fields, input) {
	const out = {};
	for (const [name, check] of Object.entries(fields)) {
		try {
			out[name] = check(input[name]);
		} catch (err) {
			if (err instanceof BadField) return { bad: name };
			throw err;
		}
	}
	return { out };
}

// Opens a player's WebSocket to the relay. The ticket comes in a header, not in
// the address, because addresses end up in logs.
async function openRelay(request, env, rooms) {
	if (request.headers.get("Upgrade")?.toLowerCase() !== "websocket") {
		return reply(426, { error: "websocket_only" }, { Upgrade: "websocket" });
	}
	const ticket = BEARER_RE.exec(request.headers.get("Authorization") ?? "")?.[1];
	const pair = ticket && (await rooms.openRelay(ticket));
	if (!pair) return reply(403, { error: "bad_ticket" });
	const relay = env.RELAY.get(env.RELAY.idFromName(pair.id));
	return relay.fetch(`https://relay/?side=${pair.side}&full=${pair.full}`, { headers: { Upgrade: "websocket" } });
}

// The key does not change, so this Worker asks for it once.
let sealWanted = null;

function sealOf(rooms) {
	sealWanted ??= Promise.resolve(rooms.privateKey())
		.then((key) => new Seal(key))
		.catch((err) => {
			sealWanted = null;
			throw err;
		});
	return sealWanted;
}

// The contents of a call and the way to answer it. Null for a sealed one that
// cannot be opened.
async function openCall(request, path, raw, rooms) {
	if (request.headers.get("Content-Type") !== SEALED_TYPE) return { content: raw, answer: reply };
	const opened = (await sealOf(rooms)).open(path, raw);
	if (!opened) return null;
	const answer = (status, body) =>
		new Response(opened.seal(JSON.stringify({ status, body })), {
			headers: { "Content-Type": SEALED_TYPE, "Cache-Control": "no-store" },
		});
	return { content: opened.content, answer };
}

export default {
	async fetch(request, env) {
		const { pathname } = new URL(request.url);
		const isRelay = pathname === "/v1/relay";
		const call = CALLS[pathname];
		if (!call && !isRelay) return reply(404, { error: "not_found" });
		if (call && request.method !== "POST") return reply(405, { error: "post_only" }, { Allow: "POST" });

		const key = request.headers.get("CF-Connecting-IP") || "unknown";
		const limits = [env.REQUEST_LIMITER.limit({ key })];
		if (isRelay || call.creates) limits.push(env.CREATE_LIMITER.limit({ key }));
		const tooMany = (await Promise.all(limits)).some((limit) => !limit.success);
		const slowDown = (answer) => answer(429, { error: "slow_down" }, { "Retry-After": "60" });
		const rooms = env.ROOMS.get(env.ROOMS.idFromName("rooms"));
		if (isRelay) return tooMany ? slowDown(reply) : openRelay(request, env, rooms);

		if (Number(request.headers.get("Content-Length")) > MAX_BODY_BYTES) return reply(413, { error: "too_large" });
		const raw = Buffer.from(await request.arrayBuffer());
		if (raw.length > MAX_BODY_BYTES) return reply(413, { error: "too_large" });
		const opened = await openCall(request, pathname, raw, rooms);
		if (!opened) return reply(400, { error: "bad_seal" });
		const { content, answer } = opened;
		if (tooMany) return slowDown(answer);
		let input;
		try {
			input = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(content));
		} catch {
			return answer(400, { error: "bad_json" });
		}
		if (typeof input !== "object" || input === null || Array.isArray(input)) return answer(400, { error: "bad_json" });
		const { out, bad } = readFields(call.fields, input);
		if (bad) return answer(400, { error: "bad_field", field: bad });

		const { status, body } = await rooms.handle(call.method, out);
		return answer(status, body);
	},

	// Once a day, see the cron trigger in wrangler.toml.
	async scheduled(controller, env) {
		await env.ROOMS.get(env.ROOMS.idFromName("rooms")).postDays();
	},
};

// ----------------------------------------------------------- Durable Object

function randomText(bytes) {
	const raw = String.fromCharCode(...crypto.getRandomValues(new Uint8Array(bytes)));
	return btoa(raw).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

// Compares two secrets in a time that does not depend on where they differ.
function sameSecret(a, b) {
	if (a.length !== b.length) return false;
	let diff = 0;
	for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
	return diff === 0;
}

export class Rooms extends DurableObject {
	constructor(ctx, env) {
		super(ctx, env);
		const num = (name) => Number(env[name]);
		this.pollMs = num("POLL_MS");
		this.slowPollMs = num("SLOW_POLL_MS");
		this.slowAbove = num("SLOW_POLL_ABOVE_REQUESTS");
		this.joinPollMs = num("JOIN_POLL_MS");
		this.holdMs = num("HOLD_MS");
		this.roomAliveMs = num("ROOM_ALIVE_MS");
		this.joinLifeMs = num("JOIN_LIFE_MS");
		this.saveSeenMs = num("SAVE_SEEN_MS");
		this.maxRooms = num("MAX_ROOMS");
		this.maxWrongPasswords = num("WRONG_PASSWORDS_PER_MINUTE");
		this.relayRequests = env.RELAY_ENABLED === "true" ? num("RELAY_REQUESTS_PER_DAY") : 0;
		this.relayStopAbove = num("RELAY_STOP_ABOVE_REQUESTS");
		this.messagesPerRequest = num("RELAY_MESSAGES_PER_REQUEST");
		this.ticketMs = num("RELAY_TICKET_MS");
		this.dailyRequests = num("DAILY_REQUESTS");
		this.warnAbove = num("WARN_ABOVE_REQUESTS");
		this.webhook = env.DISCORD_USAGE_WEBHOOK_URL;

		this.sql = ctx.storage.sql;
		this.sql.exec(
			"CREATE TABLE IF NOT EXISTS rooms (id TEXT PRIMARY KEY, data TEXT NOT NULL, seen INTEGER NOT NULL) WITHOUT ROWID;" +
				"CREATE TABLE IF NOT EXISTS secrets (name TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;",
		);
		// Signs the relay's tickets, so none has to be stored.
		this.ticketKey = this.secret("ticket", () => randomText(32));
		// Opens the sealed calls. The games have its public half.
		this.sealKey = this.secret("seal", newPrivateKey);
		this.totals = new DailyTotals(this.sql);
		// The time of a host's last poll is saved only now and then. A room that
		// can still be alive by the saved time counts as just polled, so a
		// restart hides no waiting host. An older one is a host that went away.
		this.rooms = new Map();
		const now = Date.now();
		for (const row of this.sql.exec("SELECT id, data, seen FROM rooms").toArray()) {
			if (now - row.seen > this.saveSeenMs + this.aliveMs()) this.sql.exec("DELETE FROM rooms WHERE id = ?", row.id);
			else this.rooms.set(row.id, this.liveRoom(row.id, JSON.parse(row.data), now, row.seen));
		}
	}

	// Made on the first start and kept for good.
	secret(name, make) {
		const saved = () => this.sql.exec("SELECT value FROM secrets WHERE name = ?", name).toArray()[0]?.value;
		if (!saved()) this.sql.exec("INSERT INTO secrets (name, value) VALUES (?, ?)", name, make());
		return saved();
	}

	// For the Worker only, no call reaches it.
	privateKey() {
		return this.sealKey;
	}

	async handle(method, input) {
		const now = Date.now();
		this.countRequest(now);
		this.sweep(now);
		return this[method](input, now);
	}

	countRequest(now) {
		const totals = this.totals.today(now);
		totals.requests++;
		if (totals.requests % 100 === 0) this.totals.save();
		this.warn(now, totals);
	}

	// What the free plan counts: the calls to this object, and the relay's
	// messages at their own rate.
	used(totals) {
		const relay = totals.relayMessages / this.messagesPerRequest;
		return { relay, all: totals.requests + relay };
	}

	usedToday(now) {
		return this.used(this.totals.today(now));
	}

	// Tells the maintainers once a day when much of it is gone.
	warn(now, totals) {
		const used = this.used(totals).all;
		if (!this.webhook || totals.warned || used <= this.warnAbove) return;
		totals.warned = true;
		this.totals.save();
		this.ctx.waitUntil(postToDiscord(this.webhook, warningText(now, used, this.dailyRequests)));
	}

	// Posts each finished day once. A day that Discord did not take is tried
	// again the next day.
	async postDays() {
		const now = Date.now();
		this.countRequest(now);
		if (!this.webhook) return;
		for (const { day, totals } of this.totals.unposted(now)) {
			const text = summaryText(day, totals, this.used(totals).all, this.dailyRequests);
			if (wasPlayed(totals) && !(await postToDiscord(this.webhook, text))) return;
			this.totals.setPosted(day);
		}
	}

	hostPollMs() {
		return this.usedToday(Date.now()).all > this.slowAbove ? this.slowPollMs : this.pollMs;
	}

	// The time to the next poll after one that waited for news: none, except on
	// a day when much of the free requests is gone.
	afterHoldMs() {
		const pollMs = this.hostPollMs();
		return pollMs > this.pollMs ? pollMs : 0;
	}

	// A host may miss two polls in a row, whatever the interval is, and a poll
	// that waits for news may last its full time.
	aliveMs() {
		const pollMs = this.hostPollMs();
		return Math.max(this.roomAliveMs, 3 * pollMs, this.holdMs + 2 * pollMs);
	}

	// Resolves when there is news for this room or join, or after holdMs. A newer
	// call ends the older one, whose player has most likely lost it.
	news(of) {
		this.tell(of);
		return new Promise((resolve) => {
			const timer = setTimeout(() => this.tell(of), this.holdMs);
			of.tell = () => {
				clearTimeout(timer);
				resolve();
			};
		});
	}

	tell(of) {
		of.tell?.();
		of.tell = null;
	}

	liveRoom(id, data, lastPoll, savedSeen) {
		return { id, data, lastPoll, savedSeen, joins: new Map(), wrong: { since: 0, count: 0 }, tell: null };
	}

	sweep(now) {
		const aliveMs = this.aliveMs();
		for (const room of this.rooms.values()) {
			if (now - room.lastPoll > aliveMs) {
				this.dropRoom(room);
				continue;
			}
			for (const [id, join] of room.joins) {
				// A joiner with an answer stops polling and connects.
				const quiet = !join.answer && now - join.lastPoll > this.roomAliveMs;
				if (quiet || now - join.created > this.joinLifeMs) this.endJoin(room, id);
			}
		}
	}

	dropRoom(room) {
		this.rooms.delete(room.id);
		this.sql.exec("DELETE FROM rooms WHERE id = ?", room.id);
		this.tell(room);
		for (const join of room.joins.values()) this.tell(join);
	}

	endJoin(room, joinId) {
		this.tell(room.joins.get(joinId));
		room.joins.delete(joinId);
	}

	// The players that the host counted, and those on their way to it. A host that does not count them
	// closes its room when one arrives, so for that one only the joins count.
	players(room) {
		let count = room.data.players ?? 1;
		for (const join of room.joins.values()) if (!join.refused) count++;
		return count;
	}

	places(room) {
		return room.data.maxPlayers - this.players(room);
	}

	// What the host says about its game. It is stored, so that a restart does not empty a room.
	update(room, news) {
		const told = Object.entries(news).filter(([name, value]) => value !== undefined && value !== room.data[name]);
		if (!told.length) return;
		Object.assign(room.data, Object.fromEntries(told));
		this.sql.exec("UPDATE rooms SET data = ? WHERE id = ?", JSON.stringify(room.data), room.id);
	}

	// A token is "<room id>.<secret>" for a host, "<room id>.<join id>.<secret>" for a joiner.
	hostRoom(hostToken) {
		const room = this.rooms.get(hostToken.split(".")[0]);
		return room && sameSecret(room.data.hostToken, hostToken) ? room : null;
	}

	joinOf(joinToken) {
		const [roomId, joinId] = joinToken.split(".");
		const room = this.rooms.get(roomId);
		const join = room?.joins.get(joinId);
		return join && sameSecret(join.token, joinToken) ? { room, join } : {};
	}

	// ---- the relay

	// True while the relay takes new pairs.
	relayOpen(now) {
		const used = this.usedToday(now);
		return used.relay < this.relayRequests && used.all < this.relayStopAbove;
	}

	// A ticket is "<relay id>.<side>.<last valid time>.<signature>". It opens the
	// relay again after a lost connection, which can be long after the join.
	ticket(id, side, now) {
		const text = `${id}.${side}.${now + this.ticketMs}`;
		return `${text}.${this.sign(text)}`;
	}

	sign(text) {
		return createHmac("sha256", this.ticketKey).update(text).digest("base64url");
	}

	openRelay(ticket) {
		const now = Date.now();
		this.countRequest(now);
		const end = ticket.lastIndexOf(".");
		const text = ticket.slice(0, Math.max(end, 0));
		if (!sameSecret(this.sign(text), ticket.slice(end + 1))) return null;
		const [id, side, validUntil] = text.split(".");
		return now > Number(validUntil) ? null : { id, side, full: !this.relayOpen(now) };
	}

	// A pair reports its messages, the time played, and once that it began. True
	// when it has to stop, because the day's requests are nearly gone and the
	// room list needs the rest.
	relayUsed({ messages, seconds, began }) {
		const now = Date.now();
		const totals = this.totals.today(now);
		totals.relayMessages += messages;
		totals.relaySeconds += seconds;
		if (began) totals.relayed++;
		this.countRequest(now);
		this.totals.save();
		return this.used(totals).all > this.relayStopAbove;
	}

	// ---- calls

	publicKey() {
		return { status: 200, body: { key: new Seal(this.sealKey).publicKey.toString("base64") } };
	}

	listRooms({ version, modHash }) {
		const rooms = [];
		for (const room of this.rooms.values()) {
			const { data } = room;
			// A full game stays in the list, and who wants to join it reads that it is full. A host that does not count its
			// players has no game any more when its room is full.
			if (!data.listed || (data.players === undefined && this.places(room) < 1)) continue;
			if ((version && data.version !== version) || (modHash && data.modHash !== modHash)) continue;
			rooms.push({
				roomId: room.id,
				name: data.name,
				hostName: data.hostName,
				region: data.region,
				campaign: data.campaign,
				players: this.players(room),
				maxPlayers: data.maxPlayers,
				passwordRequired: data.passwordProof !== "",
				salt: data.salt,
				version: data.version,
				modHash: data.modHash,
				...(data.running && { running: true }),
			});
			if (rooms.length >= MAX_LISTED) break;
		}
		return { status: 200, body: { rooms } };
	}

	createRoom(input, now) {
		if (input.passwordProof && !input.salt) return refuse(400, "bad_field", { field: "salt" });
		if (input.attempt) {
			for (const { id, data } of this.rooms.values()) {
				if (data.attempt === input.attempt && data.hostKey === input.hostKey) return this.created(id, data);
			}
		}
		if (this.rooms.size >= this.maxRooms) return refuse(503, "too_many_rooms");
		const id = randomText(9);
		const data = { ...input, hostToken: `${id}.${randomText(24)}` };
		this.rooms.set(id, this.liveRoom(id, data, now, now));
		this.sql.exec("INSERT INTO rooms (id, data, seen) VALUES (?, ?, ?)", id, JSON.stringify(data), now);
		const totals = this.totals.today(now);
		totals[input.campaign ? "campaignRooms" : "battleRooms"]++;
		totals.mostOpen = Math.max(totals.mostOpen, this.rooms.size);
		countVersion(totals.versions, input.version);
		this.totals.save();
		return this.created(id, data);
	}

	created(roomId, { hostToken }) {
		return { status: 200, body: { roomId, hostToken, pollMs: this.hostPollMs() } };
	}

	async pollRoom({ hostToken, wait, players, running }, now) {
		const room = this.hostRoom(hostToken);
		if (!room) return refuse(404, "room_not_found");
		room.lastPoll = now;
		this.update(room, { players, running });
		if (now - room.savedSeen >= this.saveSeenMs) {
			room.savedSeen = now;
			this.sql.exec("UPDATE rooms SET seen = ? WHERE id = ?", now, room.id);
		}
		if (wait && !this.offers(room).length) {
			await this.news(room);
			if (this.rooms.get(room.id) !== room) return refuse(404, "room_not_found");
		}
		return { status: 200, body: { joins: this.offers(room), pollMs: wait ? this.afterHoldMs() : this.hostPollMs() } };
	}

	// An offer is repeated until it is answered, so a lost reply loses no joiner.
	offers(room) {
		const offers = [];
		for (const [joinId, join] of room.joins) {
			if (join.offer && !join.answer && !join.refused) {
				const { player, offer, joinerKey, hostRelay } = join;
				offers.push({ joinId, player, offer, joinerKey, relay: hostRelay });
			}
		}
		return offers;
	}

	answerJoin({ hostToken, joinId, answer }, now) {
		const room = this.hostRoom(hostToken);
		if (!room) return refuse(404, "room_not_found");
		room.lastPoll = now;
		const join = room.joins.get(joinId);
		if (!join?.offer || join.refused) return refuse(404, "join_not_found");
		join.answer = answer;
		this.tell(join);
		return { status: 200, body: {} };
	}

	// The host's game gave up on this joiner, so its place is free again.
	dropJoin({ hostToken, joinId }) {
		const room = this.hostRoom(hostToken);
		if (!room?.joins.has(joinId)) return refuse(404, "join_not_found");
		this.endJoin(room, joinId);
		return { status: 200, body: {} };
	}

	// This joiner is in the host's game, which counts it from now on. The call may be repeated.
	arrived({ hostToken, joinId, players, direct }, now) {
		const room = this.hostRoom(hostToken);
		if (!room) return refuse(404, "room_not_found");
		room.lastPoll = now;
		this.update(room, { players });
		if (room.joins.has(joinId)) {
			this.endJoin(room, joinId);
			if (direct) {
				this.totals.today(now).direct++;
				this.totals.save();
			}
		}
		return { status: 200, body: {} };
	}

	// The host does not let this joiner in. The joiner gets the reason with its next poll, and its place
	// is free at once.
	refuseJoin({ hostToken, joinId, reason }, now) {
		const room = this.hostRoom(hostToken);
		const join = room?.joins.get(joinId);
		if (!join?.offer || join.answer) return refuse(404, "join_not_found");
		room.lastPoll = now;
		if (!join.refused) {
			const { refused } = this.totals.today(now);
			refused.by_host = (refused.by_host ?? 0) + 1;
			this.totals.save();
		}
		join.refused = reason;
		this.tell(join);
		return { status: 200, body: {} };
	}

	// The host's game says that this joiner is connected without the relay. The
	// service cannot see that. It counts once per join.
	connectedDirectly({ hostToken, joinId }, now) {
		const join = this.hostRoom(hostToken)?.joins.get(joinId);
		if (!join?.answer) return refuse(404, "join_not_found");
		if (!join.direct) {
			join.direct = true;
			this.totals.today(now).direct++;
			this.totals.save();
		}
		return { status: 200, body: {} };
	}

	closeRoom({ hostToken }) {
		const room = this.hostRoom(hostToken);
		if (!room) return refuse(404, "room_not_found");
		this.dropRoom(room);
		return { status: 200, body: {} };
	}

	createJoin({ roomId, player, version, modHash, passwordProof, attempt }, now) {
		const room = this.rooms.get(roomId);
		if (!room) return refuse(404, "room_not_found");
		const { data, wrong } = room;
		const totals = this.totals.today(now);
		const turnAway = (status, error) => {
			totals.refused[error] = (totals.refused[error] ?? 0) + 1;
			return refuse(status, error);
		};
		if (data.version !== version) return turnAway(403, "incompatible_version");
		if (data.modHash !== modHash) return turnAway(403, "incompatible_mods");
		if (now - wrong.since > 60000) Object.assign(wrong, { since: now, count: 0 });
		if (wrong.count >= this.maxWrongPasswords) return turnAway(429, "too_many_tries");
		if (!sameSecret(data.passwordProof, passwordProof)) {
			// Asking a locked room without a password is how the game learns that it needs one, and
			// the salt for it. A room that is not listed tells its salt nowhere else.
			if (!passwordProof) return refuse(403, "wrong_password", { salt: data.salt });
			wrong.count++;
			return turnAway(403, "wrong_password");
		}
		if (attempt) {
			for (const [joinId, join] of room.joins) {
				if (join.attempt === attempt) return this.joined(room, joinId, join);
			}
		}
		if (this.places(room) < 1) return turnAway(409, "room_full");

		const joinId = randomText(9);
		const join = {
			token: `${roomId}.${joinId}.${randomText(24)}`,
			player,
			created: now,
			lastPoll: now,
			offer: "",
			joinerKey: "",
			answer: "",
			refused: "",
			relay: null,
			hostRelay: null,
			direct: false,
			tell: null,
			attempt,
		};
		room.joins.set(joinId, join);
		totals.joins++;
		this.totals.save();
		if (this.relayOpen(now)) {
			const id = randomText(18);
			join.relay = this.ticket(id, "joiner", now);
			join.hostRelay = this.ticket(id, "host", now);
		}
		return this.joined(room, joinId, join);
	}

	joined({ data }, joinId, { token, relay }) {
		const { hostKey, hostName } = data;
		return { status: 200, body: { joinId, joinToken: token, hostKey, hostName, pollMs: this.joinPollMs, relay } };
	}

	offerJoin({ joinToken, offer, joinerKey }, now) {
		const { room, join } = this.joinOf(joinToken);
		if (!join) return refuse(404, "join_not_found");
		if (join.offer) return refuse(409, "already_offered");
		Object.assign(join, { offer, joinerKey, lastPoll: now });
		this.tell(room);
		return { status: 200, body: {} };
	}

	async pollJoin({ joinToken, wait }, now) {
		const { join } = this.joinOf(joinToken);
		if (!join) return refuse(404, "join_not_found");
		join.lastPoll = now;
		if (wait && !join.answer && !join.refused) {
			await this.news(join);
			if (this.joinOf(joinToken).join !== join) return refuse(404, "join_not_found");
		}
		if (join.refused) return refuse(409, "refused", { reason: join.refused });
		if (join.answer) return { status: 200, body: { answer: join.answer } };
		return { status: 200, body: { waiting: true, pollMs: wait ? 0 : this.joinPollMs } };
	}

	closeJoin({ joinToken }) {
		const { room, join } = this.joinOf(joinToken);
		if (!join) return refuse(404, "join_not_found");
		this.endJoin(room, joinToken.split(".")[1]);
		return { status: 200, body: {} };
	}
}
