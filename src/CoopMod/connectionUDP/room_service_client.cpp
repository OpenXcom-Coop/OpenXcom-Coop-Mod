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
#include "room_service_client.h"
#include "direct_link.h"
#include "relay_link.h"
#include "../CoopHttp.h"
#include "../CoopJson.h"
#include "../CoopThread.h"

#include <SDL_net.h>
#include <json/json.h>
#include <sodium.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <list>
#include <map>
#include <memory>
#include <mutex>
#include <thread>

namespace OpenXcom
{
namespace RoomService
{

namespace
{

typedef RendezvousClient::CommonConfig CommonConfig;
typedef std::array<unsigned char, crypto_scalarmult_BYTES> Key;

const char* const CANCELLED = "rendezvous cancelled";
const char* const BAD_SEAL = "bad_seal";

const uint32_t GATHER_MS = 1000;       // longest wait for this machine's public address
// Most connections work on one of the first tries, which libjuice makes in the first 1.5 s. On a slow one
// every try takes longer, so the time follows the round trip to the service.
const uint32_t DIRECT_MIN_MS = 2000, DIRECT_MAX_MS = 8000, DIRECT_ROUND_TRIPS = 10;
const uint32_t RELAY_RETRY_MS = 500;
const uint32_t JOINER_MS = 30000;      // a host gives up on a joiner that got its answer this long ago
const uint32_t HELD_ANSWER_MS = 30000; // a poll that waits for news is held for up to 20 s
const uint32_t CREATE_MS = 8000;       // a host learns this soon that the service cannot be reached
const uint32_t CLOSE_MS = 1000;        // the longest wait for the answer when a room is closed
const uint32_t PORT_MS = 1500;         // the last game's transport may still hold the port for a moment
const size_t MAX_ANSWER = 2 * 1024 * 1024;

std::atomic<uint32_t> g_hostOfflineMsForTest(0);
std::atomic<uint32_t> g_holdOpenedRoomMsForTest(0);
std::atomic<uint32_t> g_holdArrivedPlayerMsForTest(0);

uint64_t nowMs()
{
	using namespace std::chrono;
	return duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count();
}

void pauseMs(int ms)
{
	std::this_thread::sleep_for(std::chrono::milliseconds(ms));
}

bool fail(std::string* error, const std::string& message)
{
	if (error)
		*error = message;
	return false;
}

void say(const CommonConfig& cfg, const std::string& message)
{
	if (cfg.log)
		cfg.log(message);
}

bool cancelled(const CommonConfig& cfg)
{
	return cfg.cancelRequested && cfg.cancelRequested();
}

// Test only, see holdOpenedRoomForTest and holdArrivedPlayerForTest. A few ms after the cancel, what the cancel stops has
// been stopped, and a game that ends still runs.
void holdForTest(const CommonConfig& cfg, std::atomic<uint32_t>& armedMs, const std::string& what)
{
	const uint32_t ms = armedMs.exchange(0);
	if (ms == 0)
		return;
	say(cfg, "test: " + what + " is held");
	const uint64_t until = nowMs() + ms;
	while (!cancelled(cfg) && nowMs() < until)
		pauseMs(1);
	pauseMs(5);
	say(cfg, "test: " + what + (cancelled(cfg) ? " was held until the cancel" : " was not cancelled"));
}

std::string text(const Json::Value& v, const char* name)
{
	return v.isObject() && v[name].isString() ? v[name].asString() : std::string();
}

uint32_t number(const Json::Value& v, const char* name, uint32_t fallback)
{
	return v.isObject() && v[name].isUInt() ? v[name].asUInt() : fallback;
}

bool isTrue(const Json::Value& v, const char* name)
{
	return v.isObject() && v[name].isBool() && v[name].asBool();
}

// ------------------------------------------------------------- what is on this machine only

/// "host" of "scheme://host:port/path" or "host:port".
std::string hostOf(const std::string& address)
{
	const size_t scheme = address.find("://");
	const size_t start = scheme == std::string::npos ? 0 : scheme + 3;
	return address.substr(start, address.find_first_of(":/", start) - start);
}

bool isThisMachine(const std::string& host)
{
	return host == "127.0.0.1" || host == "localhost";
}

/// A game that the test harness started must never reach the service that players use.
bool underTest()
{
	const char* port = std::getenv("OXC_TEST_PORT");
	return port && *port;
}

bool isHttps(const std::string& address)
{
	return address.compare(0, 8, "https://") == 0;
}

bool allowed(const CommonConfig& cfg, std::string* error)
{
	const char* trouble = nullptr;
	if (underTest() && !isThisMachine(hostOf(cfg.serverHost)))
		trouble = "a game under test may only use a room service on this machine";
	else if (isHttps(cfg.serverHost) && cfg.serviceKey.empty() && !CoopHttp::canUseHttps())
		trouble = "Windows XP needs this server's key in rendezvous.json";
	if (!trouble)
		return true;
	say(cfg, std::string("not contacted: ") + trouble);
	return fail(error, trouble);
}

/// A host gives its port, which all its players use. A joiner gives 0.
DirectLink::Config linkConfig(const CommonConfig& cfg, uint16_t hostPort)
{
	DirectLink::Config c;
	c.localPort = hostPort;
	c.sharesPort = hostPort != 0;
	if (underTest())
		c.bindAddress = "127.0.0.1";
	const std::string host = hostOf(cfg.stunServer);
	if (!host.empty() && (!underTest() || isThisMachine(host)))
	{
		const size_t colon = cfg.stunServer.rfind(':');
		c.stunHost = host;
		c.stunPort = colon == std::string::npos ? 3478 : static_cast<uint16_t>(std::atoi(cfg.stunServer.c_str() + colon + 1));
	}
	return c;
}

// ------------------------------------------------------------- keys

std::string base64(const unsigned char* data, size_t size)
{
	std::string out(sodium_base64_encoded_len(size, sodium_base64_VARIANT_ORIGINAL), '\0');
	sodium_bin2base64(&out[0], out.size(), data, size, sodium_base64_VARIANT_ORIGINAL);
	out.pop_back(); // the terminating zero
	return out;
}

bool fromBase64(const std::string& in, unsigned char* out, size_t size)
{
	size_t length = 0;
	return sodium_base642bin(out, size, in.c_str(), in.size(), nullptr, &length, nullptr, sodium_base64_VARIANT_ORIGINAL) == 0
		&& length == size;
}

struct KeyPair
{
	Key publicKey, secretKey;

	KeyPair()
	{
		randombytes_buf(secretKey.data(), secretKey.size());
		crypto_scalarmult_base(publicKey.data(), secretKey.data());
	}
	~KeyPair() { sodium_memzero(secretKey.data(), secretKey.size()); }
};

/// One call that only the service can read, and its answer that only this game can read. For Windows XP,
/// which has to use plain HTTP. The other half is tools/room_service/src/sealed.js.
class SealedCall
{
	static const size_t NONCE = crypto_aead_chacha20poly1305_ietf_NPUBBYTES;
	static const size_t TAG = crypto_aead_chacha20poly1305_ietf_ABYTES;

	const KeyPair _own; // for this call only
	std::string _path;
	Key _callKey, _answerKey;

	static const unsigned char* bytes(const std::string& s) { return reinterpret_cast<const unsigned char*>(s.data()); }

	static void deriveKey(Key& out, const char* use, const Key& shared, const Key& own, const Key& service)
	{
		const std::string label = std::string("OpenXcom sealed ") + use + "\n";
		crypto_auth_hmacsha256_state state;
		crypto_auth_hmacsha256_init(&state, shared.data(), shared.size());
		crypto_auth_hmacsha256_update(&state, bytes(label), label.size());
		crypto_auth_hmacsha256_update(&state, own.data(), own.size());
		crypto_auth_hmacsha256_update(&state, service.data(), service.size());
		crypto_auth_hmacsha256_final(&state, out.data());
	}

public:
	static const char* contentType() { return "application/x-openxcom-sealed"; }

	/// `path` is the call's, like "/v1/rooms/list". False when the service's key is not one.
	bool seal(const std::string& serviceKey, const std::string& path, const std::string& content, std::string& out)
	{
		Key service, shared;
		if (!fromBase64(serviceKey, service.data(), service.size())
			|| crypto_scalarmult(shared.data(), _own.secretKey.data(), service.data()) != 0)
			return false;
		_path = path;
		deriveKey(_callKey, "call", shared, _own.publicKey, service);
		deriveKey(_answerKey, "answer", shared, _own.publicKey, service);
		sodium_memzero(shared.data(), shared.size());
		out.assign(reinterpret_cast<const char*>(_own.publicKey.data()), _own.publicKey.size());
		out.resize(out.size() + NONCE + content.size() + TAG);
		unsigned char* nonce = reinterpret_cast<unsigned char*>(&out[_own.publicKey.size()]);
		randombytes_buf(nonce, NONCE);
		crypto_aead_chacha20poly1305_ietf_encrypt(nonce + NONCE, nullptr, bytes(content), content.size(), bytes(_path), _path.size(),
			nullptr, nonce, _callKey.data());
		return true;
	}

	/// False when `raw` is not the service's answer to this call.
	bool open(const std::string& raw, std::string& content) const
	{
		if (raw.size() < NONCE + TAG)
			return false;
		std::string text(raw.size() - NONCE, '\0'); // the tag's place stays unused
		unsigned long long size = 0;
		if (crypto_aead_chacha20poly1305_ietf_decrypt(reinterpret_cast<unsigned char*>(&text[0]), &size, nullptr, bytes(raw) + NONCE,
				raw.size() - NONCE, bytes(_path), _path.size(), bytes(raw), _answerKey.data()) != 0)
			return false;
		text.resize(static_cast<size_t>(size));
		content.swap(text);
		return true;
	}
};

// ------------------------------------------------------------- calls to the service

/// One call on its own thread, so that whoever waits for it can do other things or give up.
struct Call
{
	std::atomic<bool> done{false};
	int status = 0; ///< 0 = no usable answer came
	Json::Value body;
	std::string trouble; ///< why none came
	uint64_t tookMs = 0;

	std::string refusal() const { return text(body, "error"); }
};
typedef std::shared_ptr<Call> CallPtr;

CallPtr start(const CommonConfig& cfg, const char* name, const Json::Value& fields, uint32_t answerMs = 10000)
{
	const std::string path = std::string("/v1/") + name;
	const bool isSealed = !cfg.serviceKey.empty() && (!isHttps(cfg.serverHost) || !CoopHttp::canUseHttps());
	CoopHttp::Request req;
	req.url = isSealed && isHttps(cfg.serverHost) ? "http" + cfg.serverHost.substr(5) : cfg.serverHost;
	while (!req.url.empty() && req.url.back() == '/')
		req.url.pop_back();
	req.url += path;
	req.contentType = isSealed ? SealedCall::contentType() : "application/json";
	req.userAgent = "OpenXcom-Coop";
	req.answerMs = static_cast<int>(answerMs);
	req.maxAnswer = MAX_ANSWER;
	Json::StreamWriterBuilder wb;
	wb["indentation"] = "";
	req.body = Json::writeString(wb, fields);

	CallPtr call = std::make_shared<Call>();
	std::shared_ptr<SealedCall> sealed;
	if (isSealed)
	{
		std::string readable;
		readable.swap(req.body);
		if (sodium_init() >= 0)
			sealed = std::make_shared<SealedCall>();
		if (!sealed || !sealed->seal(cfg.serviceKey, path, readable, req.body))
		{
			call->trouble = "the server's key in rendezvous.json cannot be used";
			call->done.store(true);
			return call;
		}
	}
	coopStartDetached([call, req, sealed]() {
		const uint64_t began = nowMs();
		CoopHttp::Answer answer = CoopHttp::post(req);
		call->tookMs = nowMs() - began;
		call->trouble = answer.error;
		if (answer.status != 0)
		{
			const bool isOpened = sealed && sealed->open(answer.body, answer.body);
			// Something else on the way may answer too, with a web page.
			if (coopReadObject(answer.body, call->body))
			{
				if (isOpened)
				{
					const Json::Value inner = call->body;
					if (inner["body"].isObject())
					{
						call->status = static_cast<int>(number(inner, "status", 0));
						call->body = inner["body"];
					}
				}
				else if (!sealed || call->refusal() == BAD_SEAL) // a service that has another key cannot seal that
					call->status = answer.status;
			}
			if (call->status == 0)
				call->trouble = "HTTP " + std::to_string(answer.status) + " without a readable answer";
		}
		call->done.store(true);
	});
	return call;
}

/// Makes the call until the service answers, also when it refuses. Null when `deadline` passed or
/// the player cancelled, with the reason in `error`. `last` is the last call that was started.
CallPtr callUntilAnswered(const CommonConfig& cfg, const char* name, const Json::Value& fields, uint64_t deadline, std::string* error, CallPtr* last = nullptr)
{
	std::string trouble = "no answer";
	for (int tries = 0;; ++tries)
	{
		CallPtr call = start(cfg, name, fields);
		if (last)
			*last = call;
		while (!call->done.load())
		{
			if (cancelled(cfg))
				return fail(error, CANCELLED), nullptr;
			if (nowMs() >= deadline)
				return fail(error, "timed out: " + trouble), nullptr;
			pauseMs(5);
		}
		if (call->status != 0)
			return call;
		trouble = call->trouble;
		say(cfg, std::string(name) + " failed: " + trouble);
		const uint64_t next = nowMs() + std::min(250 << std::min(tries, 3), 2000);
		while (nowMs() < next)
		{
			if (cancelled(cfg))
				return fail(error, CANCELLED), nullptr;
			if (nowMs() >= deadline)
				return fail(error, "timed out: " + trouble), nullptr;
			pauseMs(20);
		}
	}
}

/// Makes the calls one after another without anybody waiting for them.
void callLater(const CommonConfig& cfg, const std::vector<std::pair<const char*, Json::Value> >& calls)
{
	CommonConfig own = cfg;
	own.cancelRequested = nullptr;
	coopStartDetached([own, calls]() {
		for (const auto& call : calls)
			callUntilAnswered(own, call.first, call.second, nowMs() + 20000, nullptr);
	});
}

Json::Value withToken(const char* name, const std::string& token)
{
	Json::Value v;
	v[name] = token;
	return v;
}

/// Nobody waits any more for this call, which makes a room or takes a place in one. Once the service has done that, it is
/// told to end it with the call `end`. Otherwise others would still find the room, or the place would stay taken.
void endLater(const CommonConfig& cfg, const CallPtr& call, const char* token, const char* end)
{
	if (!call)
		return;
	CommonConfig own = cfg;
	own.cancelRequested = nullptr;
	const std::string name = token, endCall = end;
	coopStartDetached([own, call, name, endCall]() {
		const uint64_t until = nowMs() + 20000;
		while (!call->done.load() && nowMs() < until)
			pauseMs(20);
		if (call->done.load() && call->status == 200)
			callUntilAnswered(own, endCall.c_str(), withToken(name.c_str(), text(call->body, name.c_str())), nowMs() + 20000, nullptr);
	});
}

/// What the player reads for a call that the service refused.
std::string errorText(const std::string& refusal)
{
	if (refusal == "wrong_password")
		return "wrong room password";
	if (refusal == "incompatible_version" || refusal == "incompatible_mods")
		return "incompatible mods";
	if (refusal == "room_full")
		return GAME_FULL;
	if (refusal == "room_not_found" || refusal == "join_not_found")
		return "room not found";
	if (refusal == "too_many_tries")
		return "too many wrong passwords, try again in a minute";
	if (refusal == "slow_down")
		return "too many requests, try again in a minute";
	if (refusal == "too_many_rooms")
		return "there are too many rooms, try again later";
	if (refusal == BAD_SEAL)
		return "the server's key in rendezvous.json is out of date";
	return refusal.empty() ? "unreadable answer" : refusal;
}

// ------------------------------------------------------------- names, passwords and the session

std::string randomName()
{
	unsigned char raw[12];
	randombytes_buf(raw, sizeof(raw));
	char hex[2 * sizeof(raw) + 1];
	sodium_bin2hex(hex, sizeof(hex), raw, sizeof(raw));
	return hex;
}

/// What the service compares in place of the password, which never leaves the game. Empty when the
/// salt is not one that a game made.
std::string passwordProof(const std::string& password, const std::string& salt)
{
	unsigned char rawSalt[crypto_pwhash_SALTBYTES], proof[32];
	if (!fromBase64(salt, rawSalt, sizeof(rawSalt))
		|| crypto_pwhash(proof, sizeof(proof), password.data(), password.size(), rawSalt,
			crypto_pwhash_OPSLIMIT_INTERACTIVE, crypto_pwhash_MEMLIMIT_INTERACTIVE, crypto_pwhash_ALG_DEFAULT) != 0)
		return std::string();
	return base64(proof, sizeof(proof));
}

/// The session's key and number, which only the two players can work out.
struct Session
{
	std::array<unsigned char, connectionUDP::kSessionKeyBytes> key{};
	uint64_t id = 0;

	bool derive(const KeyPair& own, const std::string& otherKey, bool isHost, const std::string& roomId,
		const std::string& joinId, const std::string& password)
	{
		Key other, shared;
		if (!fromBase64(otherKey, other.data(), other.size())
			|| crypto_scalarmult(shared.data(), own.secretKey.data(), other.data()) != 0)
			return false;
		const Key& host = isHost ? own.publicKey : other;
		const Key& joiner = isHost ? other : own.publicKey;
		std::string material = "OpenXcom room session 1\n";
		material.append(reinterpret_cast<const char*>(shared.data()), shared.size());
		material.append(reinterpret_cast<const char*>(host.data()), host.size());
		material.append(reinterpret_cast<const char*>(joiner.data()), joiner.size());
		material += roomId + "\n" + joinId + "\n" + password;
		unsigned char hash[connectionUDP::kSessionKeyBytes + 8];
		crypto_generichash(hash, sizeof(hash), reinterpret_cast<const unsigned char*>(material.data()), material.size(), nullptr, 0);
		std::memcpy(key.data(), hash, key.size());
		for (size_t i = key.size(); i < sizeof(hash); ++i)
			id = (id << 8) | hash[i];
		if (id == 0)
			id = 1;
		sodium_memzero(hash, sizeof(hash));
		sodium_memzero(shared.data(), shared.size());
		sodium_memzero(&material[0], material.size());
		return true;
	}
};

// ------------------------------------------------------------- the greeting

/// The players greet each other before the game uses a path. The joiner says hello until the host
/// answers and then tells the host that this path is the one. That proves that packets arrive both
/// ways and that both have the same session key.
class Greeting
{
	enum Kind : char { HELLO = 1, WELCOME = 2, CHOSEN = 3 };
	static const size_t MAGIC = 8;
	static const size_t HEAD = MAGIC + 1;
	static const size_t NONCE = crypto_aead_xchacha20poly1305_ietf_NPUBBYTES;
	static const size_t TAG = crypto_aead_xchacha20poly1305_ietf_ABYTES;

	Session _session;
	bool _isHost = false;
	bool _welcomed = false;
	uint64_t _nextHello = 0;

	void send(PacketLink& link, Kind kind) const
	{
		unsigned char packet[HEAD + NONCE + TAG];
		std::memcpy(packet, "OXCGREET", MAGIC);
		packet[MAGIC] = static_cast<unsigned char>(kind);
		randombytes_buf(packet + HEAD, NONCE);
		crypto_aead_xchacha20poly1305_ietf_encrypt(packet + HEAD + NONCE, nullptr, nullptr, 0, packet, HEAD, nullptr,
			packet + HEAD, _session.key.data());
		link.send(reinterpret_cast<const char*>(packet), sizeof(packet));
	}

	bool is(const std::string& packet, Kind kind) const
	{
		const unsigned char* p = reinterpret_cast<const unsigned char*>(packet.data());
		return packet.size() == HEAD + NONCE + TAG && std::memcmp(p, "OXCGREET", MAGIC) == 0 && packet[MAGIC] == kind
			&& crypto_aead_xchacha20poly1305_ietf_decrypt(nullptr, nullptr, nullptr, p + HEAD + NONCE, TAG, p, HEAD,
				p + HEAD, _session.key.data()) == 0;
	}

public:
	Greeting() {}
	Greeting(const Session& session, bool isHost) : _session(session), _isHost(isHost) {}

	/// Call it every few milliseconds on a connected path. True once both agree on the path.
	bool step(PacketLink& link)
	{
		std::string packet;
		while (link.receive(packet))
		{
			if (_isHost)
			{
				if (is(packet, HELLO))
				{
					send(link, WELCOME);
					_welcomed = true;
				}
				// The joiner may be in the game already when its last greeting got lost. The
				// transport sends the packet again that is dropped here.
				else if (_welcomed && (is(packet, CHOSEN) || std::memcmp(packet.data(), "OXCGREET", std::min(packet.size(), MAGIC)) != 0))
					return true;
			}
			else if (is(packet, WELCOME))
			{
				for (int i = 0; i < 3; ++i)
					send(link, CHOSEN);
				return true;
			}
		}
		if (!_isHost && nowMs() >= _nextHello)
		{
			send(link, HELLO);
			_nextHello = nowMs() + 100;
		}
		return false;
	}
};

/// How long the direct path is tried before the relay is used.
uint32_t directMs(uint64_t roundTripMs)
{
	return static_cast<uint32_t>(std::min<uint64_t>(DIRECT_MAX_MS, std::max<uint64_t>(DIRECT_MIN_MS, DIRECT_ROUND_TRIPS * roundTripMs)));
}

/// The way over the relay. It is opened when the direct path has used half of its time, so that it is
/// ready at the end of it. Most joins never open it.
class RelayPath
{
	std::string _ticket;
	Session _session;
	bool _isHost = false, _isFull = false;
	uint64_t _openAt = 0, _useAt = 0;
	std::shared_ptr<RelayLink> _link;
	Greeting _greeting;

public:
	/// The direct path starts at `now` and has `waitMs`. The joiner's side decides, the host's answers.
	void start(const std::string& ticket, const Session& session, bool isHost, uint64_t now, uint32_t waitMs)
	{
		_ticket = ticket;
		_isFull = ticket.empty();
		_session = session;
		_isHost = isHost;
		_openAt = now + waitMs / 2;
		_useAt = isHost ? 0 : now + waitMs;
	}

	/// There is no direct path to wait for.
	void hurry()
	{
		if (_useAt != 0)
			_openAt = _useAt = 0;
	}

	/// Call it every few milliseconds. True once both players agreed to play over the relay.
	bool step(const CommonConfig& cfg, uint64_t now)
	{
		if (_ticket.empty() || now < _openAt)
			return false;
		if (!_link)
		{
			say(cfg, "no direct connection yet, opening the relay");
			_link = RelayLink::open(cfg.serverHost, _ticket);
			_greeting = Greeting(_session, _isHost);
		}
		std::string why;
		if (_link->hasEnded(&why))
		{
			say(cfg, "the relay ended the connection: " + why);
			_isFull = why == "relay_full" || why == "daily_limit";
			if (_isFull || why == "bad_ticket")
				_ticket.clear();
			_link.reset();
			_openAt = now + RELAY_RETRY_MS;
			return false;
		}
		return now >= _useAt && _link->partnerIsHere() && _greeting.step(*_link);
	}

	bool isFull() const { return _isFull; }
	const std::shared_ptr<RelayLink>& link() const { return _link; }
};

void fillResult(RendezvousClient::Result& out, const std::string& roomId, const std::string& peerName, bool isHost,
	uint16_t localPort, const Session& session, const std::shared_ptr<PacketLink>& link)
{
	out.roomId = roomId;
	out.peerPlayerName = peerName;
	out.localPort = localPort;
	out.localPlayerId = isHost ? 1 : 2;
	out.remotePlayerId = isHost ? 2 : 1;
	out.sessionId = session.id;
	out.sessionKey = session.key;
	out.link = link;
}

// ------------------------------------------------------------- the host's side

bool isPortFree(uint16_t port)
{
	if (SDLNet_Init() == -1)
		return false;
	UDPsocket sock = SDLNet_UDP_Open(port);
	if (sock)
		SDLNet_UDP_Close(sock);
	SDLNet_Quit();
	return sock != nullptr;
}

/// The port that the joiner's packets arrive on: the one the host typed in, so that a forwarded port
/// helps, or any free one. 0 when there is none.
uint16_t choosePort(uint16_t wanted)
{
	if (wanted != 0)
	{
		if (DirectLink::isShared(wanted)) // by the players who are here
			return wanted;
		const uint64_t deadline = nowMs() + PORT_MS;
		while (!isPortFree(wanted))
		{
			if (nowMs() >= deadline)
				return 0;
			pauseMs(100);
		}
		return wanted;
	}
	for (int tries = 0; tries < 20; ++tries)
	{
		const uint16_t port = static_cast<uint16_t>(49152 + randombytes_uniform(16000));
		if (isPortFree(port))
			return port;
	}
	return 0;
}

/// A joiner that the service sent, up to the greeting.
struct Joiner
{
	std::string joinId, name;
	Json::Value call; // the host's token and the join, for every call about this joiner
	Session session;
	std::shared_ptr<DirectLink> link;
	Greeting greeting;
	RelayPath relay;
	std::string ticket;
	const char* turnAway = nullptr; // the call that ends the join, in place of an answer
	uint64_t since = 0, nextAnswer = 0;
	CallPtr answer;
	bool answered = false;
};

bool prepare(Joiner& joiner, const RendezvousClient::CreateRoomConfig& cfg, const Json::Value& join, const KeyPair& keys,
	const std::string& roomId, uint16_t port)
{
	joiner.ticket = text(join, "relay");
	if (!joiner.session.derive(keys, text(join, "joinerKey"), true, roomId, joiner.joinId, cfg.password))
		return false;
	joiner.greeting = Greeting(joiner.session, true);
	joiner.link = DirectLink::create(linkConfig(cfg, port));
	// The other order would make this side the one that decides between the paths.
	return joiner.link && joiner.link->setRemote(text(join, "offer")) && joiner.link->gather();
}

enum class JoinStep { GOES_ON, IS_HERE, IS_GONE };

/// Call it every few milliseconds. With IS_HERE, `path` is the one to play over.
JoinStep step(const CommonConfig& cfg, Joiner& joiner, uint64_t now, std::shared_ptr<PacketLink>& path)
{
	if (joiner.answer && joiner.answer->done.load())
	{
		const CallPtr answer = joiner.answer;
		joiner.answer.reset();
		joiner.nextAnswer = now + 500;
		if (joiner.turnAway && answer->refusal() == "not_found") // a service that does not know this call
			joiner.turnAway = "rooms/drop";
		else if (answer->status == 404 || (joiner.turnAway && answer->status == 200))
			return JoinStep::IS_GONE;
		else if (answer->status == 200)
		{
			joiner.answered = true;
			joiner.relay.start(joiner.ticket, joiner.session, true, now, directMs(answer->tookMs));
		}
	}
	else if (!joiner.answered && !joiner.answer && now >= joiner.nextAnswer)
	{
		if (joiner.turnAway)
			joiner.answer = start(cfg, joiner.turnAway, joiner.call);
		else if (joiner.link->gathered() || now - joiner.since > GATHER_MS)
		{
			Json::Value answer = joiner.call;
			answer["answer"] = joiner.link->description();
			joiner.answer = start(cfg, "rooms/answer", answer);
		}
	}
	if (!joiner.turnAway)
	{
		if (joiner.link->connected() && joiner.greeting.step(*joiner.link))
			path = joiner.link;
		else if (joiner.relay.step(cfg, now))
			path = joiner.relay.link();
		if (path)
			return JoinStep::IS_HERE;
	}
	if (now - joiner.since <= JOINER_MS)
		return JoinStep::GOES_ON;
	say(cfg, "the player did not arrive");
	callLater(cfg, {{"rooms/drop", joiner.call}});
	return JoinStep::IS_GONE;
}

}

bool isAddress(const std::string& host)
{
	return host.compare(0, 7, "http://") == 0 || host.compare(0, 8, "https://") == 0;
}

namespace
{

// The salts of the rooms in the last lists, so that joining one with a password needs no extra call.
std::mutex g_saltMutex;
std::map<std::string, std::string> g_salts;

std::string knownSalt(const std::string& roomId)
{
	std::lock_guard<std::mutex> lock(g_saltMutex);
	const auto it = g_salts.find(roomId);
	return it == g_salts.end() ? std::string() : it->second;
}

}

bool listRooms(const RendezvousClient::ListConfig& cfg, std::vector<RendezvousClient::RoomInfo>& outRooms, std::string* error)
{
	outRooms.clear();
	if (!allowed(cfg, error))
		return false;
	Json::Value fields;
	fields["version"] = cfg.gameVersion;
	fields["modHash"] = cfg.compatibleOnly ? cfg.modHash : std::string();
	const CallPtr call = callUntilAnswered(cfg, "rooms/list", fields, nowMs() + cfg.timeoutMs, error);
	if (!call)
		return false;
	if (call->status != 200 || !call->body["rooms"].isArray())
		return fail(error, errorText(call->refusal()));

	std::map<std::string, std::string> salts;
	for (const Json::Value& r : call->body["rooms"])
	{
		RendezvousClient::RoomInfo room;
		room.roomId = text(r, "roomId");
		room.name = text(r, "name");
		room.hostName = text(r, "hostName");
		room.region = text(r, "region");
		room.players = number(r, "players", 1);
		room.maxPlayers = number(r, "maxPlayers", 2);
		room.passwordRequired = isTrue(r, "passwordRequired");
		room.isCampaign = isTrue(r, "campaign");
		room.gameVersion = text(r, "version");
		room.modHash = text(r, "modHash");
		if (room.roomId.empty())
			continue;
		salts[room.roomId] = text(r, "salt");
		outRooms.push_back(room);
	}
	std::lock_guard<std::mutex> lock(g_saltMutex);
	g_salts.swap(salts);
	return true;
}

uint32_t hostOfflineMs()
{
	const uint32_t forTest = g_hostOfflineMsForTest.load();
	return forTest ? forTest : 60000;
}

void setHostOfflineMsForTest(uint32_t ms)
{
	g_hostOfflineMsForTest.store(ms);
}

void holdOpenedRoomForTest(uint32_t ms)
{
	g_holdOpenedRoomMsForTest.store(ms);
}

void holdArrivedPlayerForTest(uint32_t ms)
{
	g_holdArrivedPlayerMsForTest.store(ms);
}

namespace
{

/// Opens the room and brings the joiners in. With `only`, the first player who is here ends that and closes the room.
bool host(const KeepRoomConfig& cfg, RendezvousClient::Result* only, std::string* error)
{
	if (!allowed(cfg, error))
		return false;
	if (sodium_init() < 0)
		return fail(error, "libsodium init failed");
	const uint16_t port = choosePort(cfg.localUdpPort);
	if (port == 0)
		return fail(error, "could not open local UDP socket for rendezvous registration");

	const KeyPair keys;
	Json::Value room;
	room["name"] = cfg.roomName;
	room["hostName"] = cfg.playerName;
	room["region"] = cfg.region;
	room["campaign"] = cfg.isCampaign;
	room["listed"] = cfg.listed;
	room["maxPlayers"] = cfg.desiredPlayers;
	room["version"] = cfg.gameVersion;
	room["modHash"] = cfg.modHash;
	room["hostKey"] = base64(keys.publicKey.data(), keys.publicKey.size());
	if (cfg.running)
		room["running"] = true;
	if (!cfg.password.empty())
	{
		unsigned char salt[crypto_pwhash_SALTBYTES];
		randombytes_buf(salt, sizeof(salt));
		room["salt"] = base64(salt, sizeof(salt));
		room["passwordProof"] = passwordProof(cfg.password, room["salt"].asString());
		if (room["passwordProof"].asString().empty())
			return fail(error, "the password could not be prepared, there is too little memory");
	}

	// Of a room that ends with its first player, the service only has to know the joiners.
	const auto players = [&cfg, only]() { return only ? 0 : 1 + cfg.guests->count(); };
	const auto gameGoesOn = [&cfg, &players]() { return (cfg.gameGoesOn && cfg.gameGoesOn()) || players() > 1; };
	// The room is made again when the service lost it, because this machine was offline for too long.
	for (bool first = !cfg.gameGoesOn;; first = false)
	{
		uint32_t told = players(); // the last number that the service got
		if (!only)
			room["players"] = told;
		room["attempt"] = randomName();
		std::string why;
		// The host of a running game is told soon as well: the caller tries again.
		const bool soon = first || gameGoesOn();
		CallPtr asked;
		const CallPtr created = callUntilAnswered(cfg, "rooms/create", room, nowMs() + (soon ? CREATE_MS : hostOfflineMs()), &why, &asked);
		if (!created)
			endLater(cfg, asked, "hostToken", "rooms/close");
		if (created && created->status != 200)
			why = errorText(created->refusal());
		if (!created || created->status != 200)
			return fail(error, soon || created || cancelled(cfg) ? why : ROOM_LOST + why);
		const std::string roomId = text(created->body, "roomId");
		const Json::Value token = withToken("hostToken", text(created->body, "hostToken"));
		holdForTest(cfg, g_holdOpenedRoomMsForTest, "the opened room");
		if (cfg.onRoomCreated)
			cfg.onRoomCreated(roomId, token["hostToken"].asString(), 0, 1, port);
		say(cfg, first ? "room is open" : "room is open again");

		Json::Value waiting = token;
		waiting["wait"] = true;
		CallPtr poll;
		std::list<Joiner> joiners;
		// The players who are here and whom the service does not count yet. One call after another, because each brings
		// the number of players.
		std::deque<Json::Value> arrivals;
		CallPtr arrival;
		uint64_t reached = nowMs(), nextPoll = 0, nextArrival = 0;
		for (bool roomIsGone = false; !roomIsGone || !joiners.empty();)
		{
			if (cancelled(cfg))
			{
				callLater(cfg, {{"rooms/close", token}});
				return fail(error, CANCELLED);
			}
			const uint64_t now = nowMs();

			if (arrival && arrival->done.load())
			{
				if (arrival->status != 0)
					arrivals.pop_front();
				arrival.reset();
				nextArrival = now + (arrivals.empty() ? 0 : 100);
			}
			if (!arrival && !arrivals.empty() && now >= nextArrival)
			{
				arrivals.front()["players"] = told = players();
				arrival = start(cfg, "rooms/arrived", arrivals.front());
			}

			// The service repeats an offer until it has the answer, so the next question waits for that.
			const bool allAnswered = std::all_of(joiners.begin(), joiners.end(), [](const Joiner& j) { return j.answered; });
			// It ends a call that waits there when it gets a new one.
			if (poll && arrivals.empty() && players() != told)
				poll.reset();
			if (!poll && !roomIsGone && now >= nextPoll && allAnswered)
			{
				told = players();
				if (!only)
					waiting["players"] = told;
				poll = start(cfg, "rooms/poll", waiting, HELD_ANSWER_MS);
			}
			if (poll && poll->done.load())
			{
				if (poll->status == 200)
				{
					reached = now;
					if (cfg.onServerLost)
						cfg.onServerLost("");
					nextPoll = now + number(poll->body, "pollMs", 1000);
					const Json::Value& joins = poll->body["joins"];
					for (Json::ArrayIndex i = 0; joins.isArray() && i < joins.size(); ++i)
					{
						joiners.emplace_back();
						Joiner& joiner = joiners.back();
						joiner.joinId = text(joins[i], "joinId");
						joiner.name = text(joins[i], "player");
						joiner.since = now;
						joiner.call = token;
						joiner.call["joinId"] = joiner.joinId;
						const std::string refusal = cfg.refusal ? cfg.refusal(joiner.name) : std::string();
						if (!refusal.empty())
						{
							say(cfg, "a player is turned away: " + refusal);
							joiner.call["reason"] = refusal;
							joiner.turnAway = "rooms/refuse";
							continue;
						}
						say(cfg, "a player joins");
						if (!prepare(joiner, cfg, joins[i], keys, roomId, port))
						{
							say(cfg, "the player's offer cannot be used");
							joiner.turnAway = "rooms/drop";
						}
					}
				}
				else if (poll->status == 404)
					roomIsGone = true;
				else
				{
					nextPoll = now + (poll->status == 429 ? 5000 : 1000);
					say(cfg, "rooms/poll failed: " + (poll->status ? poll->refusal() : poll->trouble));
					if (now - reached > hostOfflineMs() && joiners.empty())
					{
						const std::string lost = ROOM_LOST + (poll->status ? errorText(poll->refusal()) : poll->trouble);
						if (!gameGoesOn())
							return fail(error, lost);
						if (cfg.onServerLost)
							cfg.onServerLost(lost);
					}
				}
				poll.reset();
			}

			for (auto it = joiners.begin(); it != joiners.end();)
			{
				std::shared_ptr<PacketLink> path;
				const JoinStep how = step(cfg, *it, now, path);
				if (how == JoinStep::GOES_ON)
				{
					++it;
					continue;
				}
				if (how == JoinStep::IS_HERE)
				{
					say(cfg, "the player is here after " + std::to_string(now - it->since) + " ms (" + path->describe() + ")");
					RendezvousClient::Result player;
					fillResult(player, roomId, it->name, true, port, it->session, path);
					player.hostToken = token["hostToken"].asString();
					if (only)
					{
						*only = player;
						// Nobody else can join now. A room without a poll would be gone in half a minute anyway.
						// The relay itself counts the players that use it.
						if (path == it->link)
							callLater(cfg, {{"rooms/connected", it->call}, {"rooms/close", token}});
						else
							callLater(cfg, {{"rooms/close", token}});
						holdForTest(cfg, g_holdArrivedPlayerMsForTest, "the arrived player");
						return true;
					}
					cfg.guests->add(path);
					arrivals.push_back(it->call);
					arrivals.back()["direct"] = path == it->link;
					holdForTest(cfg, g_holdArrivedPlayerMsForTest, "the arrived player");
					cfg.onArrived(player);
				}
				it = joiners.erase(it);
			}
			pauseMs(joiners.empty() ? 20 : 2);
		}
		say(cfg, "the service no longer has the room");
	}
}

}

bool createRoomAndWait(const RendezvousClient::CreateRoomConfig& cfg, RendezvousClient::Result& out, std::string* error)
{
	KeepRoomConfig own;
	static_cast<RendezvousClient::CreateRoomConfig&>(own) = cfg;
	return host(own, &out, error);
}

bool keepRoom(const KeepRoomConfig& cfg, std::string* error)
{
	return host(cfg, nullptr, error);
}

void Guests::add(const std::shared_ptr<PacketLink>& link)
{
	std::lock_guard<std::mutex> lock(_mutex);
	_links.push_back(link);
}

uint32_t Guests::count() const
{
	std::lock_guard<std::mutex> lock(_mutex);
	_links.erase(std::remove_if(_links.begin(), _links.end(), [](const std::weak_ptr<PacketLink>& link) { return link.expired(); }),
		_links.end());
	return static_cast<uint32_t>(_links.size());
}

std::string refusalText(const std::string& reason)
{
	if (reason == NAME_IN_USE)
		return "That player name is already in use.";
	if (reason == NOT_IN_CAMPAIGN)
		return "You are not a player in this campaign.";
	if (reason == HAS_STARTED)
		return "The battle has already started.";
	if (reason == NO_NAME)
		return "Your player name is missing.";
	if (reason == IS_FULL)
		return GAME_FULL;
	return "the host refused: " + reason; // of a newer version
}

bool joinRoomAndWait(const RendezvousClient::JoinRoomConfig& cfg, RendezvousClient::Result& out, std::string* error)
{
	if (!allowed(cfg, error))
		return false;
	if (cfg.gameVersion.empty() || cfg.modHash.empty())
		return fail(error, "incompatible mods"); // it matches no host
	if (sodium_init() < 0)
		return fail(error, "libsodium init failed");
	const uint64_t began = nowMs(), deadline = began + cfg.timeoutMs;

	// The addresses are collected while the service is asked. Any port will do here. The one that Direct
	// Connect gives is the host's, which another game on this machine may be using.
	const std::shared_ptr<DirectLink> link = DirectLink::create(linkConfig(cfg, 0));
	if (!link || !link->gather())
		return fail(error, "could not open a local UDP socket");

	Json::Value fields;
	fields["roomId"] = cfg.roomId;
	fields["player"] = cfg.playerName;
	fields["version"] = cfg.gameVersion;
	fields["modHash"] = cfg.modHash;
	fields["attempt"] = randomName();
	std::string salt = cfg.password.empty() ? std::string() : knownSalt(cfg.roomId);
	CallPtr joined;
	for (;;)
	{
		if (!salt.empty())
			fields["passwordProof"] = passwordProof(cfg.password, salt);
		CallPtr asked;
		joined = callUntilAnswered(cfg, "joins/create", fields, deadline, error, &asked);
		if (!joined)
		{
			endLater(cfg, asked, "joinToken", "joins/close");
			return false;
		}
		if (joined->status == 200)
			break;
		// A room that is not listed tells its salt here.
		if (joined->refusal() != "wrong_password" || cfg.password.empty() || !salt.empty() || text(joined->body, "salt").empty())
			return fail(error, errorText(joined->refusal()));
		salt = text(joined->body, "salt");
	}

	const Json::Value token = withToken("joinToken", text(joined->body, "joinToken"));
	// Gives the place back.
	const auto leave = [&](const std::string& why) {
		callLater(cfg, {{"joins/close", token}});
		return fail(error, why);
	};
	const KeyPair keys;
	Session session;
	if (!session.derive(keys, text(joined->body, "hostKey"), false, cfg.roomId, text(joined->body, "joinId"), cfg.password))
		return leave("unreadable answer");

	while (!link->gathered() && nowMs() - began < GATHER_MS)
	{
		if (cancelled(cfg))
			return leave(CANCELLED);
		pauseMs(2);
	}
	Json::Value offer = token;
	offer["offer"] = link->description();
	offer["joinerKey"] = base64(keys.publicKey.data(), keys.publicKey.size());
	if (offer["offer"].asString().empty())
		return leave("this machine has no network address");
	std::string why;
	const CallPtr offered = callUntilAnswered(cfg, "joins/offer", offer, deadline, &why);
	if (!offered)
		return leave(why);
	// 409: an earlier try arrived and only its answer got lost.
	if (offered->status != 200 && offered->status != 409)
		return leave(errorText(offered->refusal()));

	Json::Value waiting = token;
	waiting["wait"] = true;
	CallPtr poll;
	bool answered = false;
	Greeting greeting(session, false);
	RelayPath relay;
	const uint32_t waitMs = directMs(std::min(joined->tookMs, offered->tookMs));
	std::shared_ptr<PacketLink> path;
	uint64_t nextPoll = 0;
	while (!path)
	{
		if (cancelled(cfg))
			return leave(CANCELLED);
		const uint64_t now = nowMs();
		if (now >= deadline)
			return leave(!answered ? NO_ANSWER : relay.isFull() ? RELAY_FULL : NO_PATH);
		if (!answered)
		{
			if (!poll && now >= nextPoll)
				poll = start(cfg, "joins/poll", waiting, HELD_ANSWER_MS);
			if (poll && poll->done.load())
			{
				const std::string answer = text(poll->body, "answer");
				if (poll->status == 200 && !answer.empty())
				{
					if (!link->setRemote(answer))
						return leave("unreadable answer");
					answered = true;
					relay.start(text(joined->body, "relay"), session, false, now, waitMs);
				}
				else if (poll->status == 409 && poll->refusal() == "refused")
					return fail(error, refusalText(text(poll->body, "reason"))); // the place is free already
				else if (poll->status == 404)
					return leave(errorText(poll->refusal()));
				else if (poll->status != 200)
				{
					say(cfg, "joins/poll failed: " + (poll->status ? poll->refusal() : poll->trouble));
					nextPoll = now + 500;
				}
				poll.reset();
			}
		}
		else
		{
			if (link->failed())
				relay.hurry();
			if (link->connected() && greeting.step(*link))
				path = link;
			else if (relay.step(cfg, now))
				path = relay.link();
		}
		pauseMs(2);
	}
	say(cfg, "joined after " + std::to_string(nowMs() - began) + " ms (" + path->describe() + ")");
	fillResult(out, cfg.roomId, text(joined->body, "hostName"), false, 0, session, path);
	holdForTest(cfg, g_holdArrivedPlayerMsForTest, "the arrived player");
	return true;
}

bool closeRoom(const RendezvousClient::RoomControlConfig& cfg, std::string* error)
{
	if (!allowed(cfg, error))
		return false;
	// The game's own thread waits here, so not for long. The call goes on without it, and a room whose
	// host no longer polls disappears by itself.
	const CallPtr call = start(cfg, "rooms/close", withToken("hostToken", cfg.hostToken));
	const uint64_t deadline = nowMs() + std::min(cfg.timeoutMs, CLOSE_MS);
	while (!call->done.load())
	{
		if (nowMs() >= deadline)
			return true;
		pauseMs(5);
	}
	// 404: it is closed already, which the host's side does itself once the players are connected.
	return call->status == 200 || call->status == 404
		|| fail(error, call->status ? errorText(call->refusal()) : call->trouble);
}

}
}
