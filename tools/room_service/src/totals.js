// Daily totals: how much of the free plan was used and how public rooms were
// played. There is one row per UTC day, kept for good. It holds totals only,
// never a player's or a room's name or an address.

const VERSION_RE = /^\d[0-9A-Za-z.+-]{0,23}$/;
const MAX_VERSIONS = 10;
const DISCORD_TIMEOUT_MS = 5000;

const REFUSALS = {
	wrong_password: "wrong password",
	too_many_tries: "too many wrong passwords",
	incompatible_version: "other game version",
	incompatible_mods: "other mods",
	room_full: "room full",
	by_host: "by the host",
};

const dayOf = (time) => new Date(time).toISOString().slice(0, 10);

const nothing = () => ({
	requests: 0,
	relayMessages: 0,
	campaignRooms: 0,
	battleRooms: 0,
	mostOpen: 0,
	joins: 0,
	refused: {},
	direct: 0,
	relayed: 0,
	relaySeconds: 0,
	versions: {},
	warned: false,
});

export class DailyTotals {
	constructor(sql) {
		this.sql = sql;
		sql.exec(
			"CREATE TABLE IF NOT EXISTS days (day TEXT PRIMARY KEY, totals TEXT NOT NULL, posted INTEGER NOT NULL DEFAULT 0) WITHOUT ROWID",
		);
		this.day = "";
	}

	// Today's totals, to read and to change. A change is lost at a restart
	// until save() is called.
	today(now) {
		const day = dayOf(now);
		if (day !== this.day) {
			if (this.day) this.save();
			const [row] = this.sql.exec("SELECT totals FROM days WHERE day = ?", day).toArray();
			this.day = day;
			this.totals = { ...nothing(), ...(row && JSON.parse(row.totals)) };
		}
		return this.totals;
	}

	save() {
		this.sql.exec(
			"INSERT INTO days (day, totals) VALUES (?, ?) ON CONFLICT (day) DO UPDATE SET totals = excluded.totals",
			this.day,
			JSON.stringify(this.totals),
		);
	}

	// The finished days of the last week that were not posted yet.
	unposted(now) {
		return this.sql
			.exec("SELECT day, totals FROM days WHERE posted = 0 AND day < ? AND day >= ? ORDER BY day", dayOf(now), dayOf(now - 7 * 86400000))
			.toArray()
			.map(({ day, totals }) => ({ day, totals: { ...nothing(), ...JSON.parse(totals) } }));
	}

	setPosted(day) {
		this.sql.exec("UPDATE days SET posted = 1 WHERE day = ?", day);
	}
}

// Adds one to a named count. The version comes from the player's computer, so
// only what looks like one is kept, and only a few of them.
export function countVersion(versions, version) {
	const known = Object.hasOwn(versions, version);
	const name = known || (VERSION_RE.test(version) && Object.keys(versions).length < MAX_VERSIONS) ? version : "other";
	versions[name] = (versions[name] ?? 0) + 1;
}

export const wasPlayed = (totals) => totals.campaignRooms + totals.battleRooms + totals.joins + totals.relayMessages > 0;

const number = (value) => Math.round(value).toLocaleString("en-US");

const list = (counts, names) =>
	Object.entries(counts)
		.sort((a, b) => b[1] - a[1])
		.map(([key, count]) => `${names?.[key] ?? key} ${number(count)}`)
		.join(", ");

const share = (used, limit) => `${number(used)} of ${number(limit)} (${Math.round((100 * used) / limit)}%)`;

export function summaryText(day, totals, used, limit) {
	const refused = Object.values(totals.refused).reduce((sum, count) => sum + count, 0);
	return [
		`**Public rooms on ${day}**`,
		`Rooms opened: ${number(totals.campaignRooms + totals.battleRooms)} (campaign ${number(totals.campaignRooms)}, single battle ${number(totals.battleRooms)}), most open at once: ${number(totals.mostOpen)}`,
		`Joins accepted: ${number(totals.joins)}, refused: ${number(refused)}${refused ? ` (${list(totals.refused, REFUSALS)})` : ""}`,
		`Connected directly: ${number(totals.direct)}, over the relay: ${number(totals.relayed)} (${(totals.relaySeconds / 3600).toFixed(1)} hours played)`,
		`Game versions: ${list(totals.versions) || "none"}`,
		`Free requests used: ${share(used, limit)}`,
	].join("\n");
}

export function warningText(now, used, limit) {
	return [
		`**Public rooms: today's free requests are going fast**`,
		`${share(used, limit)} at ${new Date(now).toISOString().slice(11, 16)} UTC. They start again at midnight UTC.`,
	].join("\n");
}

// True when Discord took the message.
export async function postToDiscord(webhook, content) {
	try {
		const response = await fetch(webhook, {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({ content, allowed_mentions: { parse: [] } }),
			signal: AbortSignal.timeout(DISCORD_TIMEOUT_MS),
		});
		await response.body?.cancel();
		if (response.ok) return true;
		console.warn(`Discord refused the message: ${response.status}`);
	} catch (err) {
		console.warn(`Discord could not be reached: ${err.name}`);
	}
	return false;
}
