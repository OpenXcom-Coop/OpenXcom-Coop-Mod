// Relay: carries the game between two players who cannot connect directly.
// There is one Durable Object per pair. Each player keeps one WebSocket open
// to it, and every binary message from one goes to the other unchanged. The
// games encrypt what they send. None of it is stored or logged.
//
// The object may sleep between messages. That keeps the sockets open and
// costs no run time, but clears the memory, so the count of messages is
// attached to the sockets. The storage holds two values: "since", the time up
// to which the pair's playing time is not reported yet, and "began", so that a
// pair that connects again is not counted as another game. A pair counts as a
// game after a few seconds: the games also open the relay when their direct
// connection is late, and leave at once when it comes after all.

import { DurableObject } from "cloudflare:workers";

// Why the relay closes a player's socket, with the WebSocket close code.
const CLOSE_CODES = {
	too_large: 1009,
	replaced: 4000, // the same player connected again
	no_partner: 4001,
	too_many_messages: 4002,
	daily_limit: 4003,
};

const partnerIs = (here) => JSON.stringify({ partner: here });

export class Relay extends DurableObject {
	constructor(ctx, env) {
		super(ctx, env);
		const num = (name) => Number(env[name]);
		this.aloneMs = num("RELAY_ALONE_MS");
		this.maxMessage = num("RELAY_MAX_MESSAGE_BYTES");
		this.maxMessages = num("RELAY_MAX_MESSAGES_PER_MINUTE");
		this.maxBytes = num("RELAY_MAX_BYTES_PER_MINUTE");
		this.reportEvery = num("RELAY_REPORT_EVERY_MESSAGES");
		this.ticketMs = num("RELAY_TICKET_MS");
		this.beganMs = num("RELAY_BEGAN_MS");
		this.began = false;
		this.kv = ctx.storage.kv;
		this.minute = { since: 0, messages: 0, bytes: 0 };
		// Answered without waking the object, and free.
		ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
	}

	socketOf(side) {
		return this.ctx.getWebSockets(side).find((ws) => ws.readyState === WebSocket.OPEN);
	}

	partnerOf(side) {
		return this.socketOf(side === "host" ? "joiner" : "host");
	}

	// Called by the Worker for a player whose ticket the room service accepted.
	// `full` means that the relay's share of the day is used up: only a pair
	// that is still playing gets a socket then.
	async fetch(request) {
		const { searchParams } = new URL(request.url);
		const side = searchParams.get("side");
		const partner = this.partnerOf(side);
		if (searchParams.get("full") === "true" && !partner) {
			return Response.json({ error: "relay_full" }, { status: 503, headers: { "Cache-Control": "no-store" } });
		}

		const old = this.socketOf(side);
		const [client, server] = Object.values(new WebSocketPair());
		this.ctx.acceptWebSocket(server, [side]);
		server.serializeAttachment(0);
		if (old) this.close(old, "replaced");
		if (partner) {
			await this.ctx.storage.deleteAlarm();
			partner.send(partnerIs(true));
			server.send(partnerIs(true));
			if (!this.kv.get("since")) this.kv.put("since", Date.now());
		} else {
			this.kv.delete("since"); // left over when both connections were cut at once
			await this.ctx.storage.setAlarm(Date.now() + this.aloneMs);
		}
		return new Response(null, { status: 101, webSocket: client });
	}

	async webSocketMessage(ws, message) {
		const size = message.byteLength ?? message.length;
		if (size > this.maxMessage) return this.closeBoth("too_large");
		const now = Date.now();
		const { minute } = this;
		if (now - minute.since > 60000) Object.assign(minute, { since: now, messages: 0, bytes: 0 });
		minute.messages++;
		minute.bytes += size;
		if (minute.messages > this.maxMessages || minute.bytes > this.maxBytes) return this.closeBoth("too_many_messages");

		// Text is for the relay itself, and "ping" never gets here.
		if (typeof message !== "string") this.partnerOf(this.ctx.getTags(ws)[0])?.send(message);

		const unreported = ws.deserializeAttachment() + 1;
		const began = this.beginsNow(now);
		const due = began || unreported >= this.reportEvery;
		ws.serializeAttachment(due ? 0 : unreported);
		if (due) await this.report(unreported, began);
	}

	// True once for a pair, when it has been together long enough to be a game.
	beginsNow(now) {
		if (this.began ||= this.kv.get("began") ?? false) return false;
		if (now - (this.kv.get("since") ?? now) < this.beganMs) return false;
		this.kv.put("began", true);
		return true;
	}

	async webSocketClose(ws) {
		ws.close();
		await this.left(ws);
	}

	async webSocketError(ws) {
		await this.left(ws);
	}

	async left(ws) {
		const [side] = this.ctx.getTags(ws);
		const unreported = ws.deserializeAttachment();
		ws.serializeAttachment(0);
		if (!this.socketOf(side)) { // else the player already connected again
			const partner = this.partnerOf(side);
			partner?.send(partnerIs(false));
			// Alone too long, or nobody left and the tickets run out.
			await this.ctx.storage.setAlarm(Date.now() + (partner ? this.aloneMs : this.ticketMs));
		}
		if (unreported || this.kv.get("since")) await this.report(unreported);
	}

	async alarm() {
		const waiting = ["host", "joiner"].map((side) => this.socketOf(side)).filter(Boolean);
		if (waiting.length === 1) this.close(waiting[0], "no_partner");
		if (!waiting.length) await this.ctx.storage.deleteAll();
	}

	// Tells the room service what this pair used since the last report. It
	// answers whether the day's requests are nearly gone.
	async report(messages, began = false) {
		const now = Date.now();
		const seconds = (now - (this.kv.get("since") ?? now)) / 1000;
		if (this.socketOf("host") && this.socketOf("joiner")) this.kv.put("since", now);
		else this.kv.delete("since");
		try {
			const rooms = this.env.ROOMS.get(this.env.ROOMS.idFromName("rooms"));
			if (await rooms.relayUsed({ messages, seconds, began })) this.closeBoth("daily_limit");
		} catch (err) {
			console.warn(`relay report failed: ${err.name}`);
		}
	}

	close(ws, reason) {
		ws.close(CLOSE_CODES[reason], reason);
	}

	closeBoth(reason) {
		for (const ws of this.ctx.getWebSockets()) {
			if (ws.readyState === WebSocket.OPEN) this.close(ws, reason);
		}
	}
}
