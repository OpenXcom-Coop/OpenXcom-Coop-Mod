/*
 * Copyright 2010-2026 OpenXcom Developers.
 *
 * This file is part of OpenXcom.
 *
 * OpenXcom is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * OpenXcom is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with OpenXcom.  If not, see <http://www.gnu.org/licenses/>.
 */
#include "relay_link.h"

#include <SDL_net.h>
#include <json/json.h>
#include <sodium.h>

#include <algorithm>
#include <chrono>
#include <cstdlib>
#include <deque>
#include <mutex>
#include <thread>

namespace OpenXcom
{

namespace
{

const uint64_t WINDOW_MS = 80;       // the packets of this long make one message, as long as a step of the game's clock
const uint64_t GATHER_MS = 2;        // the transport hands over what it has to say packet by packet
const size_t FULL_MESSAGE = 64 * 1024;  // does not wait for the window
const size_t MAX_MESSAGE = 256 * 1024;  // the relay takes 1 MiB
const size_t MAX_WAITING = 64 * 1024 * 1024; // more than any campaign: the connection has stalled
const uint64_t HANDSHAKE_MS = 10000;
const uint64_t CLOSE_MS = 500;       // the relay may answer our goodbye this long

enum Opcode : unsigned char { CONTINUATION = 0, TEXT = 1, BINARY = 2, CLOSE = 8, PING = 9, PONG = 10 };

uint64_t nowMs()
{
	using namespace std::chrono;
	return duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count();
}

/// A WebSocket frame as a client sends it. The mask is part of the protocol and hides nothing.
std::string frame(Opcode opcode, const std::string& body)
{
	std::string out(1, static_cast<char>(0x80 | opcode));
	if (body.size() < 126)
		out += static_cast<char>(0x80 | body.size());
	else
	{
		const int bytes = body.size() < 65536 ? 2 : 8;
		out += static_cast<char>(0x80 | (bytes == 2 ? 126 : 127));
		for (int i = bytes - 1; i >= 0; --i)
			out += static_cast<char>((static_cast<uint64_t>(body.size()) >> (8 * i)) & 0xff);
	}
	char mask[4];
	randombytes_buf(mask, sizeof(mask));
	out.append(mask, sizeof(mask));
	const size_t start = out.size();
	out += body;
	for (size_t i = 0; i < body.size(); ++i)
		out[start + i] = static_cast<char>(out[start + i] ^ mask[i % 4]);
	return out;
}

/// Takes one frame from the front of `in`. False when it is not complete yet.
bool takeFrame(std::string& in, bool& isLast, Opcode& opcode, std::string& body, bool& isBroken)
{
	const unsigned char* p = reinterpret_cast<const unsigned char*>(in.data());
	if (in.size() < 2)
		return false;
	isLast = (p[0] & 0x80) != 0;
	opcode = static_cast<Opcode>(p[0] & 0x0f);
	uint64_t size = p[1] & 0x7f;
	size_t head = 2;
	const int bytes = size == 126 ? 2 : size == 127 ? 8 : 0;
	if (in.size() < head + bytes)
		return false;
	if (bytes)
	{
		size = 0;
		for (int i = 0; i < bytes; ++i)
			size = (size << 8) | p[head + i];
		head += bytes;
	}
	if ((p[1] & 0x80) != 0 || size > MAX_WAITING) // a server does not mask
	{
		isBroken = true;
		return false;
	}
	if (in.size() < head + size)
		return false;
	body.assign(in, head, static_cast<size_t>(size));
	in.erase(0, head + static_cast<size_t>(size));
	return true;
}

std::string errorOf(const std::string& json)
{
	Json::CharReaderBuilder rb;
	std::unique_ptr<Json::CharReader> reader(rb.newCharReader());
	Json::Value v;
	std::string errors;
	if (reader->parse(json.data(), json.data() + json.size(), &v, &errors) && v.isObject() && v["error"].isString())
		return v["error"].asString();
	return std::string();
}

/// One TCP connection, closed at the end.
struct Socket
{
	TCPsocket tcp = nullptr;
	SDLNet_SocketSet set = nullptr;
	bool netIsUp = false;

	bool open(const std::string& host, uint16_t port, std::string& trouble)
	{
		netIsUp = SDLNet_Init() == 0;
		IPaddress address;
		if (!netIsUp || SDLNet_ResolveHost(&address, host.c_str(), port) != 0)
			return trouble = "its address was not found", false;
		tcp = SDLNet_TCP_Open(&address);
		if (!tcp)
			return trouble = "no connection", false;
		set = SDLNet_AllocSocketSet(1);
		if (!set || SDLNet_TCP_AddSocket(set, tcp) == -1)
			return trouble = "no socket set", false;
		return true;
	}

	~Socket()
	{
		if (set)
			SDLNet_FreeSocketSet(set);
		if (tcp)
			SDLNet_TCP_Close(tcp);
		if (netIsUp)
			SDLNet_Quit();
	}

	bool write(const std::string& bytes) { return SDLNet_TCP_Send(tcp, bytes.data(), static_cast<int>(bytes.size())) == static_cast<int>(bytes.size()); }

	/// Appends what arrived within `waitMs`. False when the connection is gone.
	bool read(std::string& in, uint32_t waitMs)
	{
		char buffer[32 * 1024];
		for (uint32_t wait = waitMs;; wait = 0)
		{
			const int ready = SDLNet_CheckSockets(set, wait);
			if (ready <= 0)
				return ready == 0;
			const int got = SDLNet_TCP_Recv(tcp, buffer, sizeof(buffer));
			if (got <= 0)
				return false;
			in.append(buffer, got);
			if (in.size() > MAX_MESSAGE)
				return true;
		}
	}
};

}

struct RelayLink::State
{
	std::string host, ticket;
	uint16_t port = 80;

	mutable std::mutex mutex;
	std::string outgoing; ///< packets, each after its size in two bytes
	uint64_t outgoingSince = 0;
	std::deque<std::string> received;
	bool partner = false, ended = false, leave = false;
	std::string why;

	void end(const std::string& reason)
	{
		std::lock_guard<std::mutex> lock(mutex);
		if (!ended)
			why = reason;
		ended = true;
		partner = false;
	}

	bool shouldLeave() const
	{
		std::lock_guard<std::mutex> lock(mutex);
		return leave;
	}

	/// One message's worth of whole packets.
	std::string takeOutgoing()
	{
		std::lock_guard<std::mutex> lock(mutex);
		size_t size = 0;
		while (size < outgoing.size())
		{
			const size_t next = size + 2 + ((static_cast<unsigned char>(outgoing[size]) << 8) | static_cast<unsigned char>(outgoing[size + 1]));
			if (next > MAX_MESSAGE)
				break;
			size = next;
		}
		std::string message = outgoing.substr(0, size);
		outgoing.erase(0, size);
		return message;
	}

	/// The other player's message. False when it is not one of ours.
	bool take(const std::string& message)
	{
		std::lock_guard<std::mutex> lock(mutex);
		for (size_t at = 0; at < message.size();)
		{
			if (message.size() - at < 2)
				return false;
			const size_t size = (static_cast<unsigned char>(message[at]) << 8) | static_cast<unsigned char>(message[at + 1]);
			at += 2;
			if (size == 0 || message.size() - at < size)
				return false;
			received.emplace_back(message, at, size);
			at += size;
		}
		return true;
	}

	void run();
	bool shakeHands(Socket& socket, std::string& in, std::string& trouble);
	bool handle(Opcode opcode, const std::string& body, Socket& socket, std::string& reason);
};

bool RelayLink::State::shakeHands(Socket& socket, std::string& in, std::string& trouble)
{
	unsigned char raw[16];
	randombytes_buf(raw, sizeof(raw));
	char key[32];
	sodium_bin2base64(key, sizeof(key), raw, sizeof(raw), sodium_base64_VARIANT_ORIGINAL);
	const std::string request = "GET /v1/relay HTTP/1.1\r\nHost: " + host + (port == 80 ? "" : ":" + std::to_string(port))
		+ "\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: " + key
		+ "\r\nAuthorization: Bearer " + ticket + "\r\nUser-Agent: OpenXcom-Coop\r\n\r\n";
	trouble = "no answer";
	if (!socket.write(request))
		return false;
	const uint64_t deadline = nowMs() + HANDSHAKE_MS;
	size_t end = std::string::npos;
	bool isOpen = true;
	while ((end = in.find("\r\n\r\n")) == std::string::npos)
	{
		if (!isOpen || nowMs() >= deadline || shouldLeave() || in.size() > 16 * 1024)
			return false;
		isOpen = socket.read(in, 20);
	}
	const int status = in.compare(0, 7, "HTTP/1.") == 0 ? std::atoi(in.c_str() + 9) : 0;
	const std::string rest = in.substr(end + 4);
	if (status == 101)
	{
		// Who answers here does not matter: only the other player can make packets that are taken.
		in = rest;
		return true;
	}
	in = rest;
	for (const uint64_t until = nowMs() + 1000; isOpen && errorOf(in).empty() && nowMs() < until;)
		isOpen = socket.read(in, 20);
	trouble = errorOf(in);
	if (trouble.empty())
		trouble = "HTTP " + std::to_string(status);
	return false;
}

/// False at the end of the connection.
bool RelayLink::State::handle(Opcode opcode, const std::string& body, Socket& socket, std::string& reason)
{
	switch (opcode)
	{
	case BINARY:
		if (take(body))
			return true;
		reason = "an unreadable message";
		return false;
	case TEXT:
	{
		const bool here = body.find("\"partner\":true") != std::string::npos;
		if (!here && body.find("\"partner\":false") == std::string::npos)
			return true;
		std::lock_guard<std::mutex> lock(mutex);
		// What the two said before does not reach the end of it, so this connection cannot go on.
		if (partner)
		{
			reason = "partner_left";
			return false;
		}
		partner = here;
		return true;
	}
	case CLOSE:
		reason = body.size() > 2 ? body.substr(2) : "closed by the relay";
		return false;
	case PING:
		return socket.write(frame(PONG, body));
	default:
		return true;
	}
}

void RelayLink::State::run()
{
	Socket socket;
	std::string in, trouble;
	if (!socket.open(host, port, trouble) || !shakeHands(socket, in, trouble))
		return end(trouble);

	std::string message, reason = "connection lost"; // a message can come in several frames
	Opcode messageOpcode = BINARY;
	uint64_t nextMessage = 0;
	for (;;)
	{
		bool isLast = false, isBroken = false;
		Opcode opcode = CONTINUATION;
		std::string body;
		while (takeFrame(in, isLast, opcode, body, isBroken))
		{
			if (opcode < CLOSE)
			{
				if (opcode != CONTINUATION)
				{
					messageOpcode = opcode;
					message.clear();
				}
				message += body;
				if (!isLast)
					continue;
				body.swap(message);
				message.clear();
				opcode = messageOpcode;
			}
			if (!handle(opcode, body, socket, reason))
				return end(reason);
		}
		if (isBroken)
			return end("an unreadable message");

		const uint64_t now = nowMs();
		size_t waiting = 0;
		uint64_t since = 0;
		bool leaving = false;
		{
			std::lock_guard<std::mutex> lock(mutex);
			waiting = outgoing.size();
			since = outgoingSince;
			leaving = leave;
		}
		if (waiting > MAX_WAITING)
			return end("the connection has stalled");
		if (waiting && (leaving || waiting >= FULL_MESSAGE || (now >= nextMessage && now >= since + GATHER_MS)))
		{
			if (!socket.write(frame(BINARY, takeOutgoing())))
				return end(reason);
			nextMessage = now + WINDOW_MS;
			if (waiting > MAX_MESSAGE)
				continue;
		}
		if (leaving)
		{
			// Wait for the relay's goodbye, so that the last message is not cut off.
			socket.write(frame(CLOSE, std::string("\x03\xe8", 2)));
			for (const uint64_t until = nowMs() + CLOSE_MS; nowMs() < until && socket.read(in, 20);)
				in.clear();
			return end("left");
		}
		if (!socket.read(in, waiting ? 1 : 5))
			return end(reason);
	}
}

std::shared_ptr<RelayLink> RelayLink::open(const std::string& service, const std::string& ticket)
{
	const std::shared_ptr<State> state = std::make_shared<State>();
	const size_t scheme = service.find("://");
	const size_t start = scheme == std::string::npos ? 0 : scheme + 3;
	const std::string address = service.substr(start, service.find('/', start) - start);
	const size_t colon = address.find(':');
	state->host = address.substr(0, colon);
	if (colon != std::string::npos)
		state->port = static_cast<uint16_t>(std::atoi(address.c_str() + colon + 1));
	state->ticket = ticket;
	std::thread([state]() { state->run(); }).detach();
	return std::shared_ptr<RelayLink>(new RelayLink(state));
}

RelayLink::~RelayLink()
{
	std::lock_guard<std::mutex> lock(_state->mutex);
	_state->leave = true;
}

bool RelayLink::partnerIsHere() const
{
	std::lock_guard<std::mutex> lock(_state->mutex);
	return _state->partner;
}

void RelayLink::send(const char* data, size_t size)
{
	if (size == 0 || size > 0xffff)
		return;
	std::lock_guard<std::mutex> lock(_state->mutex);
	if (_state->ended)
		return;
	if (_state->outgoing.empty())
		_state->outgoingSince = nowMs();
	_state->outgoing += static_cast<char>(size >> 8);
	_state->outgoing += static_cast<char>(size & 0xff);
	_state->outgoing.append(data, size);
}

bool RelayLink::receive(std::string& packet)
{
	std::lock_guard<std::mutex> lock(_state->mutex);
	if (_state->received.empty())
		return false;
	packet = std::move(_state->received.front());
	_state->received.pop_front();
	return true;
}

bool RelayLink::hasEnded(std::string* why) const
{
	std::lock_guard<std::mutex> lock(_state->mutex);
	if (why)
		*why = _state->why;
	return _state->ended;
}

}
