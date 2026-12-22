// Room service: lists public co-op rooms and introduces a joining player to
// the host. It never carries game traffic.
//
// Every call is a POST with a JSON body (see README.md). The Worker checks
// the request and passes it to one Durable Object that holds every room.
// There is exactly one object: the free plan's run time covers one that is
// awake all day, not two.
//
// Rooms are kept in memory and written to the object's storage, so they
// survive a restart. Joins stay in memory only. They last a minute at most,
// and the offers and answers in them carry players' network addresses, which
// are never written to storage.

import { DurableObject } from "cloudflare:workers";

const MAX_BODY_BYTES = 20 * 1024;
const MAX_LISTED = 128;
const MAX_PLAYERS = 4;
const RELAY_TIMEOUT_MS = 3000;

const KEY_RE = /^[A-Za-z0-9+/_-]{43}=?$/; // 32 bytes in base64
const SECRET_RE = /^[A-Za-z0-9+/_=-]{1,128}$/;
const TOKEN_RE = /^[A-Za-z0-9_.-]{1,128}$/;
const ID_RE = /^[A-Za-z0-9_-]{1,32}$/;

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

const version = exact(64);
const modHash = exact(128);
const description = exact(8 * 1024); // a connection offer or answer
const token = match(TOKEN_RE);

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
			version,
			modHash,
			salt: optional(match(SECRET_RE), ""),
			passwordProof: optional(match(SECRET_RE), ""),
			hostKey: match(KEY_RE),
		},
	},
	"/v1/rooms/poll": { method: "pollRoom", fields: { hostToken: token } },
	"/v1/rooms/answer": {
		method: "answerJoin",
		fields: { hostToken: token, joinId: match(ID_RE), answer: description },
	},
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
		},
	},
	"/v1/joins/offer": {
		method: "offerJoin",
		fields: { joinToken: token, offer: description, joinerKey: match(KEY_RE) },
	},
	"/v1/joins/poll": { method: "pollJoin", fields: { joinToken: token } },
	"/v1/joins/close": { method: "closeJoin", fields: { joinToken: token } },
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

// Credentials for Cloudflare's relay, for one join. Null when they cannot be
// had: the join goes on without a relay.
async function mintRelay(env) {
	const ttl = Number(env.RELAY_TTL_SECONDS);
	try {
		const response = await fetch(
			`${env.RELAY_API}/v1/turn/keys/${env.TURN_KEY_ID}/credentials/generate-ice-servers`,
			{
				method: "POST",
				headers: { Authorization: `Bearer ${env.TURN_KEY_API_TOKEN}`, "Content-Type": "application/json" },
				body: JSON.stringify({ ttl }),
				signal: AbortSignal.timeout(RELAY_TIMEOUT_MS),
			},
		);
		if (!response.ok) {
			console.warn(`relay credentials refused: ${response.status}`);
			return null;
		}
		const { iceServers } = await response.json();
		const turn = iceServers.find((server) => server.username && server.credential);
		// The game relays over UDP only.
		const servers = turn.urls
			.map((url) => /^turn:([^:?]+):(\d+)\?transport=udp$/.exec(url))
			.filter(Boolean)
			.map(([, host, port]) => ({ host, port: Number(port) }));
		if (!servers.length) return null;
		return { servers, username: turn.username, password: turn.credential, ttlSeconds: ttl };
	} catch (err) {
		console.warn(`relay credentials failed: ${err.name}`);
		return null;
	}
}

export default {
	async fetch(request, env) {
		const call = CALLS[new URL(request.url).pathname];
		if (!call) return reply(404, { error: "not_found" });
		if (request.method !== "POST") return reply(405, { error: "post_only" }, { Allow: "POST" });

		const key = request.headers.get("CF-Connecting-IP") || "unknown";
		const limits = [env.REQUEST_LIMITER.limit({ key })];
		if (call.creates) limits.push(env.CREATE_LIMITER.limit({ key }));
		if ((await Promise.all(limits)).some((limit) => !limit.success)) {
			return reply(429, { error: "slow_down" }, { "Retry-After": "60" });
		}

		if (Number(request.headers.get("Content-Length")) > MAX_BODY_BYTES) return reply(413, { error: "too_large" });
		const raw = await request.arrayBuffer();
		if (raw.byteLength > MAX_BODY_BYTES) return reply(413, { error: "too_large" });
		let input;
		try {
			input = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(raw));
		} catch {
			return reply(400, { error: "bad_json" });
		}
		if (typeof input !== "object" || input === null || Array.isArray(input)) return reply(400, { error: "bad_json" });
		const { out, bad } = readFields(call.fields, input);
		if (bad) return reply(400, { error: "bad_field", field: bad });

		const rooms = env.ROOMS.get(env.ROOMS.idFromName("rooms"));
		const { status, body, mint } = await rooms.handle(call.method, out);
		if (status === 200 && call.method === "createJoin") body.relay = mint ? await mintRelay(env) : null;
		return reply(status, body);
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

const today = (now) => new Date(now).toISOString().slice(0, 10);

export class Rooms extends DurableObject {
	constructor(ctx, env) {
		super(ctx, env);
		const num = (name) => Number(env[name]);
		this.pollMs = num("POLL_MS");
		this.slowPollMs = num("SLOW_POLL_MS");
		this.slowAbove = num("SLOW_POLL_ABOVE_REQUESTS");
		this.joinPollMs = num("JOIN_POLL_MS");
		this.roomAliveMs = num("ROOM_ALIVE_MS");
		this.joinLifeMs = num("JOIN_LIFE_MS");
		this.saveSeenMs = num("SAVE_SEEN_MS");
		this.maxRooms = num("MAX_ROOMS");
		this.maxWrongPasswords = num("WRONG_PASSWORDS_PER_MINUTE");
		this.relayPerDay = env.RELAY_ENABLED === "true" && env.TURN_KEY_ID && env.TURN_KEY_API_TOKEN ? num("RELAY_PER_DAY") : 0;

		this.sql = ctx.storage.sql;
		this.sql.exec(
			"CREATE TABLE IF NOT EXISTS rooms (id TEXT PRIMARY KEY, data TEXT NOT NULL, seen INTEGER NOT NULL) WITHOUT ROWID;" +
				"CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, day TEXT NOT NULL, value INTEGER NOT NULL) WITHOUT ROWID;",
		);
		this.counters = { requests: { day: "", value: 0 }, relays: { day: "", value: 0 } };
		for (const row of this.sql.exec("SELECT name, day, value FROM counters")) {
			this.counters[row.name] = { day: row.day, value: row.value };
		}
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

	async handle(method, input) {
		const now = Date.now();
		this.count("requests", now, 100);
		this.sweep(now);
		return this[method](input, now);
	}

	// Counts per UTC day, saved at every `every`-th step.
	count(name, now, every) {
		const counter = this.counters[name];
		const day = today(now);
		if (counter.day !== day) Object.assign(counter, { day, value: 0 });
		counter.value++;
		if (counter.value % every === 0) {
			this.sql.exec("INSERT OR REPLACE INTO counters (name, day, value) VALUES (?, ?, ?)", name, day, counter.value);
		}
	}

	hostPollMs() {
		const requests = this.counters.requests;
		const busy = requests.day === today(Date.now()) && requests.value > this.slowAbove;
		return busy ? this.slowPollMs : this.pollMs;
	}

	// A host may miss two polls in a row, whatever the interval is.
	aliveMs() {
		return Math.max(this.roomAliveMs, 3 * this.hostPollMs());
	}

	liveRoom(id, data, lastPoll, savedSeen) {
		return { id, data, lastPoll, savedSeen, joins: new Map(), wrong: { since: 0, count: 0 } };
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
				if (quiet || now - join.created > this.joinLifeMs) room.joins.delete(id);
			}
		}
	}

	dropRoom(room) {
		this.rooms.delete(room.id);
		this.sql.exec("DELETE FROM rooms WHERE id = ?", room.id);
	}

	places(room) {
		return room.data.maxPlayers - 1 - room.joins.size;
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

	listRooms({ version, modHash }) {
		const rooms = [];
		for (const room of this.rooms.values()) {
			const { data } = room;
			if (!data.listed || this.places(room) < 1) continue;
			if ((version && data.version !== version) || (modHash && data.modHash !== modHash)) continue;
			rooms.push({
				roomId: room.id,
				name: data.name,
				hostName: data.hostName,
				region: data.region,
				campaign: data.campaign,
				players: 1 + room.joins.size,
				maxPlayers: data.maxPlayers,
				passwordRequired: data.passwordProof !== "",
				salt: data.salt,
				version: data.version,
				modHash: data.modHash,
			});
			if (rooms.length >= MAX_LISTED) break;
		}
		return { status: 200, body: { rooms } };
	}

	createRoom(input, now) {
		if (input.passwordProof && !input.salt) return refuse(400, "bad_field", { field: "salt" });
		if (this.rooms.size >= this.maxRooms) return refuse(503, "too_many_rooms");
		const id = randomText(9);
		const data = { ...input, hostToken: `${id}.${randomText(24)}` };
		this.rooms.set(id, this.liveRoom(id, data, now, now));
		this.sql.exec("INSERT INTO rooms (id, data, seen) VALUES (?, ?, ?)", id, JSON.stringify(data), now);
		return { status: 200, body: { roomId: id, hostToken: data.hostToken, pollMs: this.hostPollMs() } };
	}

	pollRoom({ hostToken }, now) {
		const room = this.hostRoom(hostToken);
		if (!room) return refuse(404, "room_not_found");
		room.lastPoll = now;
		if (now - room.savedSeen >= this.saveSeenMs) {
			room.savedSeen = now;
			this.sql.exec("UPDATE rooms SET seen = ? WHERE id = ?", now, room.id);
		}
		// An offer is repeated until it is answered, so a lost reply loses no joiner.
		const joins = [];
		for (const [joinId, join] of room.joins) {
			if (join.offer && !join.answer) {
				joins.push({ joinId, player: join.player, offer: join.offer, joinerKey: join.joinerKey });
			}
		}
		return { status: 200, body: { joins, pollMs: this.hostPollMs() } };
	}

	answerJoin({ hostToken, joinId, answer }, now) {
		const room = this.hostRoom(hostToken);
		if (!room) return refuse(404, "room_not_found");
		room.lastPoll = now;
		const join = room.joins.get(joinId);
		if (!join || !join.offer) return refuse(404, "join_not_found");
		join.answer = answer;
		return { status: 200, body: {} };
	}

	closeRoom({ hostToken }) {
		const room = this.hostRoom(hostToken);
		if (!room) return refuse(404, "room_not_found");
		this.dropRoom(room);
		return { status: 200, body: {} };
	}

	createJoin({ roomId, player, version, modHash, passwordProof }, now) {
		const room = this.rooms.get(roomId);
		if (!room) return refuse(404, "room_not_found");
		const { data, wrong } = room;
		if (data.version !== version) return refuse(403, "incompatible_version");
		if (data.modHash !== modHash) return refuse(403, "incompatible_mods");
		if (now - wrong.since > 60000) Object.assign(wrong, { since: now, count: 0 });
		if (wrong.count >= this.maxWrongPasswords) return refuse(429, "too_many_tries");
		if (!sameSecret(data.passwordProof, passwordProof)) {
			// Asking a locked room without a password is how the game learns that it needs one.
			if (passwordProof) wrong.count++;
			return refuse(403, "wrong_password");
		}
		if (this.places(room) < 1) return refuse(409, "room_full");

		const joinId = randomText(9);
		const join = {
			token: `${roomId}.${joinId}.${randomText(24)}`,
			player,
			created: now,
			lastPoll: now,
			offer: "",
			joinerKey: "",
			answer: "",
		};
		room.joins.set(joinId, join);
		const relays = this.counters.relays;
		const mint = this.relayPerDay > 0 && (relays.day !== today(now) || relays.value < this.relayPerDay);
		if (mint) this.count("relays", now, 1);
		return {
			status: 200,
			body: { joinId, joinToken: join.token, hostKey: data.hostKey, hostName: data.hostName, pollMs: this.joinPollMs },
			mint,
		};
	}

	offerJoin({ joinToken, offer, joinerKey }, now) {
		const { join } = this.joinOf(joinToken);
		if (!join) return refuse(404, "join_not_found");
		if (join.offer) return refuse(409, "already_offered");
		Object.assign(join, { offer, joinerKey, lastPoll: now });
		return { status: 200, body: {} };
	}

	pollJoin({ joinToken }, now) {
		const { join } = this.joinOf(joinToken);
		if (!join) return refuse(404, "join_not_found");
		join.lastPoll = now;
		return { status: 200, body: join.answer ? { answer: join.answer } : { waiting: true, pollMs: this.joinPollMs } };
	}

	closeJoin({ joinToken }) {
		const { room, join } = this.joinOf(joinToken);
		if (!join) return refuse(404, "join_not_found");
		room.joins.delete(joinToken.split(".")[1]);
		return { status: 200, body: {} };
	}
}
