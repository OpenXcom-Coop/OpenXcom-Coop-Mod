/*
 * connectionUDP <-> connectionTCP integration glue.
 *
 * This file is intentionally written to use the existing connectionTCP state
 * instead of maintaining a second set of multiplayer variables.
 *
 * Integration model:
 *  - outgoing JSON comes from the queue of this connection (CoopLines)
 *  - incoming ordered JSON goes to the queue of the game thread there
 *  - connectionTCP::updateCoopTask() drains that queue and calls
 *    connectionTCP::onTCPMessage(stateString, obj), so UDP and TCP share the
 *    same packet execution path
 *  - static connectionTCP lobby/session variables are updated directly here
 *
 */

#include "connection_udp_glue.h"
#include "packet_link.h"
#include "../connectionTCP.h"
#include "../CoopConnectFailure.h"
#include "../CoopLines.h"
#include "../CoopThread.h"
#include "connection_rendezvous_glue.h"
#include "../BattleAuthority.h"
#include "../../Engine/Logger.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstring>
#include <deque>
#include <map>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include <json/json.h>

namespace OpenXcom
{

// These are globals of connectionTCP.cpp. Newer state of it, such as
// connectionTCP::session.sessionLocked, is used directly below.
extern int onConnect;
extern bool onTcpHost;
extern bool coopSession;

/// One player at the other end of a UDP connection.
struct UdpPeer
{
	std::shared_ptr<connectionUDP> transport;
	unsigned line = 0; // the connection in CoopLines
};

// Held while the session starts, while a player is added and while all of it stops. Whoever brings a player in is not the game's thread, which
// stops it.
static std::mutex s_udpPeerMutex;
static std::mutex s_udpListMutex;       // guards the list below, and is held for a moment only
static std::vector<UdpPeer> s_udpPeers; // a client has the host here, a host has every player
static std::atomic<bool> s_udpEnabled{false}; // the connections of this session are UDP ones
static std::atomic<bool> s_udpHost{false};    // and this game is their host
static std::atomic<bool> s_udpHostStays{false}; // openUdpHost(): the host goes on taking players when nobody is left
static std::thread s_udpPingThread;
static std::atomic<bool> s_udpPingStop(false);

static std::vector<UdpPeer> udpPeers()
{
	std::lock_guard<std::mutex> lock(s_udpListMutex);
	return s_udpPeers;
}

// true while this HOST holds a paused battle (peer left mid-Active, the
// authority spared and peerAbsent latched by disconnectTCP()), also while a player was on its way back into it.
static bool udpPausedBattleHeld()
{
	const BattleAuthority& a = coopBattleAuthority();
	const CoopBattlePhase phase = a.phase.load();
	return a.hostSim.load() && a.peerAbsent.load() && (phase == CoopBattlePhase::Active || phase == CoopBattlePhase::Handshake);
}

// Nothing of an earlier connection is left for the next one. The battle belongs to the game thread: a connection that is
// started on another thread leaves it alone.
static void clearEarlierSession()
{
	if (coopOnGameThread())
		clearNetworkSessionQueues(!udpPausedBattleHeld());
	else
		clearNetworkTransportQueues();
}

static std::string jsonToCompactString(const Json::Value& v)
{
	Json::StreamWriterBuilder wb;
	wb["indentation"] = "";
	return Json::writeString(wb, v);
}

static uint64_t readDirectSessionId(const unsigned char* p)
{
	uint64_t v = 0;
	for (int i = 0; i < 8; ++i)
		v = (v << 8) | static_cast<uint64_t>(p[i]);
	if (v == 0)
		v = 1;
	return v;
}

static bool deriveDirectLanSession(const std::string& password,
								   uint64_t& sessionId,
								   std::array<unsigned char, connectionUDP::kSessionKeyBytes>& sessionKey)
{
	if (sodium_init() < 0)
		return false;

	std::string material = "OpenXcom connectionUDP direct LAN v1\n";
	material += password;

	unsigned char hash[crypto_generichash_BYTES];
	if (crypto_generichash(hash,
						   sizeof(hash),
						   reinterpret_cast<const unsigned char*>(material.data()),
						   static_cast<unsigned long long>(material.size()),
						   nullptr,
						   0) != 0)
	{
		return false;
	}

	sessionId = readDirectSessionId(hash);
	std::memcpy(sessionKey.data(), hash, sessionKey.size());
	sodium_memzero(hash, sizeof(hash));
	return true;
}

/// A connection is over: it ended by itself, or this side wants no more of it. Returns true when the session has nobody left to watch.
static bool udpPeerEnded(const UdpPeer& peer)
{
	peer.transport->stop(); // it lets go of the path, which the room of this game counts
	bool nobodyLeft = false;
	{
		std::lock_guard<std::mutex> lock(s_udpListMutex);
		s_udpPeers.erase(std::remove_if(s_udpPeers.begin(), s_udpPeers.end(),
			[&peer](const UdpPeer& other) { return other.line == peer.line; }), s_udpPeers.end());
		nobodyLeft = s_udpPeers.empty();
	}
	DebugLog("connectionUDP: peer disconnected / UDP worker stopped\n");
	if (peer.transport->whyLinkEnded() == "daily_limit")
		coopNoteConnectionEnd("The relay has reached today's free limit.\nIt resets at midnight UTC.");

	if (!s_udpHost)
	{
		CoopLines::close(peer.line);
		s_udpEnabled = false;
		handleUdpRemotePeerLost();
		return true;
	}
	const CoopLines::Ended ended = CoopLines::end(peer.line);
	if (ended == CoopLines::Ended::OneOfMore) // the game thread reads it from the messages
		return false;
	if (s_udpHostStays)
	{
		if (ended == CoopLines::Ended::Last)
			handleUdpRemotePeerLost();
		return false;
	}
	if (ended == CoopLines::Ended::Stranger && !nobodyLeft)
		return false;
	s_udpEnabled = false;
	handleUdpRemotePeerLost();
	return true;
}

static void startUdpPingThread()
{
	s_udpPingStop.store(false);
	if (s_udpPingThread.joinable())
		s_udpPingThread.join();

	s_udpPingThread = std::thread([]()
	{
		for (unsigned round = 0; !s_udpPingStop.load(); ++round)
		{
			for (const UdpPeer& peer : udpPeers())
			{
				if (!peer.transport->isRunning() || CoopLines::mustEnd(peer.line))
				{
					if (udpPeerEnded(peer))
						return;
				}
				// The round trip comes from the transport. A PING in the queue of the game's messages would have to wait for them.
				else if (round % 20 == 0 && peer.transport->isPeerReady() && peer.transport->currentRttMs() != 0)
					CoopLines::setPing(peer.line, static_cast<unsigned>(peer.transport->currentRttMs()));
			}
			std::this_thread::sleep_for(std::chrono::milliseconds(50));
		}
	});
}

static void stopUdpPingThread()
{
	s_udpPingStop.store(true);
	if (s_udpPingThread.joinable())
		s_udpPingThread.join();
}

static void enqueueInitServerPacket(const std::string& playerName)
{
	Json::Value hello;
	hello["state"] = "INIT_SERVER";
	hello["playername"] = playerName.empty() ? "Player" : playerName;
	enqueueTx(jsonToCompactString(hello));
}

bool isConnectionUDPActive()
{
	if (!s_udpEnabled)
		return false;
	if (s_udpHostStays)
		return true;
	for (const UdpPeer& peer : udpPeers())
		if (peer.transport->isRunning())
			return true;
	return false;
}

bool udpHostStays()
{
	return s_udpHostStays.load();
}

static std::atomic<bool> s_udpPeerStarting{false};

bool isUdpPeerStarting()
{
	return s_udpPeerStarting.load();
}

struct UdpStarting
{
	UdpStarting() { s_udpPeerStarting.store(true); }
	~UdpStarting() { s_udpPeerStarting.store(false); }
};

// Use this when replacing sendTCPPacketStaticData(...) in connectionTCP.cpp.
// It pushes into the same queue as TCP, so loopData()/game code does not need
// to know whether the active transport is TCP or UDP.
void sendUDPPacketStaticData(std::string data)
{
	// Keep one enqueue path for TCP and UDP. Normal gameplay code may keep
	// calling sendTCPPacketStaticData(...); this wrapper exists for new UDP-only
	// call sites and testing.
	enqueueTx(std::move(data));
}

/// One UDP port of this host for all its players. Each address that looks for the game's session gets a path of its own.
class UdpHostPort
{
	struct Socket
	{
		std::mutex mutex;
		UDPsocket sock = nullptr;
	};

	class Path : public PacketLink
	{
	public:
		Path(const std::shared_ptr<Socket>& socket, const IPaddress& to) : _socket(socket), _to(to) {}
		void send(const char* data, size_t size) override
		{
			UDPpacket packet = {};
			packet.channel = -1;
			packet.data = reinterpret_cast<Uint8*>(const_cast<char*>(data));
			packet.len = packet.maxlen = static_cast<int>(size);
			packet.address = _to;
			std::lock_guard<std::mutex> lock(_socket->mutex);
			if (_socket->sock)
				SDLNet_UDP_Send(_socket->sock, -1, &packet);
		}
		bool receive(std::string& packet) override
		{
			std::lock_guard<std::mutex> lock(_mutex);
			if (_waiting.empty())
				return false;
			packet = std::move(_waiting.front());
			_waiting.pop_front();
			return true;
		}
		std::string describe() const override { return "the host's own UDP port"; }
		void put(const UDPpacket& packet)
		{
			std::lock_guard<std::mutex> lock(_mutex);
			_waiting.emplace_back(reinterpret_cast<const char*>(packet.data), static_cast<size_t>(packet.len));
		}

	private:
		std::shared_ptr<Socket> _socket;
		IPaddress _to;
		std::mutex _mutex;
		std::deque<std::string> _waiting;
	};

public:
	~UdpHostPort() { close(); }

	/// @a onGuest runs on this port's thread. It gets the path and whether the port is closing.
	bool open(uint16_t port, uint64_t sessionId,
		const std::function<void(const std::shared_ptr<PacketLink>&, const std::function<bool()>&)>& onGuest)
	{
		if (SDLNet_Init() == -1)
			return false;
		_socket = std::make_shared<Socket>();
		_socket->sock = SDLNet_UDP_Open(port);
		UDPpacket* packet = _socket->sock ? SDLNet_AllocPacket(2048) : nullptr;
		if (!packet)
		{
			if (_socket->sock)
				SDLNet_UDP_Close(_socket->sock);
			_socket.reset();
			SDLNet_Quit();
			return false;
		}
		_thread = std::thread([this, sessionId, onGuest, packet]()
		{
			std::map<std::pair<Uint32, Uint16>, std::weak_ptr<Path>> paths;
			while (!_stop)
			{
				for (;;)
				{
					{
						std::lock_guard<std::mutex> lock(_socket->mutex);
						if (SDLNet_UDP_Recv(_socket->sock, packet) <= 0)
							break;
					}
					std::weak_ptr<Path>& known = paths[{ packet->address.host, packet->address.port }];
					std::shared_ptr<Path> path = known.lock();
					const bool isNew = !path;
					if (isNew)
					{
						if (!connectionUDP::looksForSession(packet->data, static_cast<size_t>(packet->len), sessionId))
							continue;
						path = std::make_shared<Path>(_socket, packet->address);
						known = path;
					}
					path->put(*packet);
					if (isNew)
						onGuest(path, [this]() { return _stop.load(); });
				}
				SDL_Delay(1);
			}
			SDLNet_FreePacket(packet);
		});
		return true;
	}

	void close()
	{
		_stop = true;
		if (_thread.joinable())
			_thread.join();
		if (!_socket)
			return;
		{
			std::lock_guard<std::mutex> lock(_socket->mutex);
			SDLNet_UDP_Close(_socket->sock);
			_socket->sock = nullptr;
		}
		_socket.reset();
		SDLNet_Quit();
	}

private:
	std::shared_ptr<Socket> _socket;
	std::atomic<bool> _stop{false};
	std::thread _thread;
};

static std::unique_ptr<UdpHostPort> s_udpHostPort; // under s_udpPeerMutex

/// Ends every UDP connection. The caller holds s_udpPeerMutex.
static void stopUdpTransports()
{
	s_udpHostPort.reset(); // before the others: it brings players in
	stopUdpPingThread();
	std::vector<UdpPeer> peers;
	{
		std::lock_guard<std::mutex> lock(s_udpListMutex);
		peers.swap(s_udpPeers);
	}
	for (const UdpPeer& peer : peers)
	{
		peer.transport->stop();
		CoopLines::close(peer.line);
	}
	s_udpHostStays = false;
}

/// The state of a session whose connections are UDP ones. The caller holds s_udpPeerMutex.
static void beginUdpSession(bool isHost)
{
	// Reuse existing connectionTCP/global state. Do not create duplicate UDP
	// lobby variables.
	s_udpEnabled = true;
	s_udpHost = isHost;
	connectionTCP::session.role = isHost ? CoopRole::Host : CoopRole::Client;
	onTcpHost = isHost;
	onConnect = 1;

	connectionTCP::session.sessionLocked = false;
	connectionTCP::isPlayerReady = false;
	connectionTCP::isPlayersReady = false;
	connectionTCP::LobbyFileStatus = -1;
	connectionTCP::lobby_timer = -1;

	startUdpPingThread();
}

/// Takes the lock for a thread that brings a player in, unless this game leaves meanwhile: who leaves holds the lock and waits for that thread.
static bool lockUnlessCancelled(std::unique_lock<std::mutex>& lock, const std::function<bool()>& cancelled)
{
	while (!lock.try_lock())
	{
		if (cancelled && cancelled())
			return false;
		std::this_thread::sleep_for(std::chrono::milliseconds(2));
	}
	return !cancelled || !cancelled();
}

/// Starts the transport to one player. The caller holds s_udpPeerMutex.
static std::shared_ptr<connectionUDP> addTransport(connectionUDP::Config cfg, bool isHost)
{
	const unsigned line = CoopLines::open(!isHost, true);
	cfg.localPlayerId = isHost ? 1u : 2u;
	cfg.remotePlayerId = isHost ? 2u : 1u;
	cfg.enablePortGuessing = true;
	cfg.portGuessRadius = 32;

	cfg.popTx = [line](std::string& out) -> bool
	{
		return CoopLines::next(line, out);
	};

	cfg.pushRx = [line](std::string&& msg) -> bool
	{
		takeLineMessage(line, std::move(msg));
		return true;
	};

	cfg.log = [](const std::string& s)
	{
		DebugLog(("connectionUDP: " + s + "\n").c_str());
		// the transport logs only its few state changes (start failures, the authenticated / locked
		// peer endpoint, a peer timeout) and a stall report; none reached openxcom.log before
		Log(LOG_INFO) << "[coop-udp] " << s;
	};

	const std::string remote = cfg.link ? " path=" + cfg.link->describe() : " remote=" + cfg.remoteHost + ":" + std::to_string(cfg.remotePort);
	const std::shared_ptr<connectionUDP> transport = std::make_shared<connectionUDP>();
	if (!transport->start(cfg))
	{
		DebugLog("connectionUDP: start failed\n");
		// the transport's own reason goes to DebugLog only; a failed start (e.g. the local port in use)
		// sets onConnect -3 at once, which reads in openxcom.log as a partner lost with no cause
		Log(LOG_INFO) << "[coop-udp] transport start failed: role=" << (isHost ? "host" : "client") << " localPort=" << cfg.localPort
			<< remote << " sdl='" << SDLNet_GetError() << "'";
		CoopLines::close(line);
		return nullptr;
	}
	Log(LOG_INFO) << "[coop-udp] transport started: role=" << (isHost ? "host" : "client") << " localPort=" << cfg.localPort << remote;
	std::lock_guard<std::mutex> lock(s_udpListMutex);
	s_udpPeers.push_back({ transport, line });
	return transport;
}

static void noteUdpStartFailure(uint16_t localPort)
{
	const std::string why = coopListenFailureText(localPort, true);
	coopNoteConnectFailure(why.empty() ? std::string("The UDP connection could not be started: ") + SDLNet_GetError() + "." : why);
	s_udpEnabled = false;
	onConnect = -3;
}

bool openUdpHost(const std::function<bool()>& cancelled)
{
	std::unique_lock<std::mutex> lock(s_udpPeerMutex, std::defer_lock);
	if (!lockUnlessCancelled(lock, cancelled))
		return false;
	const UdpStarting starting;
	stopUdpTransports();
	clearEarlierSession();
	coopNoteConnectionEnd(std::string());
	s_udpHostStays = true;
	coopSession = false; // until a player is in
	beginUdpSession(true);
	return true;
}

// Start after rendezvous has returned peer endpoint, session id and key.
bool startUdpPeer(const std::string& remoteHost,
				  uint16_t remotePort,
				  uint16_t localPort,
				  uint64_t sessionId,
				  const std::array<unsigned char, connectionUDP::kSessionKeyBytes>& sessionKey,
				  bool isHost,
				  const std::string& playerName,
				  bool sendInitServerWhenClient,
				  const std::shared_ptr<PacketLink>& link,
				  const std::function<bool()>& cancelled)
{
	// Whoever cancels stops the transport after that, under this lock: a player who arrives late cannot start it again.
	std::unique_lock<std::mutex> lock(s_udpPeerMutex, std::defer_lock);
	if (!lockUnlessCancelled(lock, cancelled))
	{
		Log(LOG_INFO) << "[coop-udp] transport not started: this game has left";
		return false;
	}

	connectionUDP::Config cfg;
	cfg.localPort = localPort;
	cfg.remoteHost = remoteHost;
	cfg.remotePort = remotePort;
	cfg.sessionId = sessionId;
	cfg.sessionKey = sessionKey;
	cfg.link = link;

	// One more player for a host that has others, or that waits for them: nothing changes for those who are here.
	if (isHost && s_udpEnabled && s_udpHost && (s_udpHostStays || !udpPeers().empty()))
		return addTransport(cfg, true) != nullptr;

	const UdpStarting starting;
	stopUdpTransports();

	// Start every UDP session with clean shared packet queues.
	// This prevents stale packets from a previous host/client session from
	// being delivered after a new peer joins.
	// the relist rejoin still drops the old peer's queues, but a held
	// paused battle keeps its authority, so offerRejoinBattle() finds it still paused.
	clearEarlierSession();
	coopNoteConnectionEnd(std::string());

	const std::weak_ptr<connectionUDP> transport = addTransport(cfg, isHost);
	if (transport.expired())
	{
		noteUdpStartFailure(localPort);
		return false;
	}

	coopSession = true;
	beginUdpSession(isHost);

	// Match the old TCP client behavior. In the TCP path, the joining client
	// sends INIT_SERVER once after connecting. With UDP, wait until the peer
	// authentication/hole punching has actually completed.
	if (!isHost && sendInitServerWhenClient)
	{
		DebugLog("connectionUDP: waiting before INIT_SERVER until peer ready\n");

		coopStartDetached([playerName, transport]()
		{
			for (int i = 0; i < 300; ++i) // 30 seconds max
			{
				{
					const std::shared_ptr<connectionUDP> peer = transport.lock();
					if (!peer || !peer->isRunning())
					{
						DebugLog("connectionUDP: INIT_SERVER cancelled, UDP inactive\n");
						return;
					}
					if (peer->isPeerReady())
					{
						DebugLog("connectionUDP: sending INIT_SERVER now\n");
						enqueueInitServerPacket(playerName);
						return;
					}
				}
				std::this_thread::sleep_for(std::chrono::milliseconds(100));
			}

			DebugLog("connectionUDP: INIT_SERVER timeout waiting for peer ready\n");
		});
	}

	return true;
}

bool addUdpPeer(const std::shared_ptr<PacketLink>& link,
				uint64_t sessionId,
				const std::array<unsigned char, connectionUDP::kSessionKeyBytes>& sessionKey,
				const std::function<bool()>& cancelled)
{
	return startUdpPeer(std::string(), 0, 0, sessionId, sessionKey, true, std::string(), false, link, cancelled);
}

bool startDirectLanHost(uint16_t localUdpPort,
						const std::string& playerName,
						const std::string& password)
{
	if (localUdpPort == 0)
		localUdpPort = 3000;

	uint64_t sessionId = 0;
	std::array<unsigned char, connectionUDP::kSessionKeyBytes> sessionKey{};
	if (!deriveDirectLanSession(password, sessionId, sessionKey))
	{
		DebugLog("connectionUDP direct LAN host: failed to derive session key\n");
		onConnect = -3;
		return false;
	}

	DebugLog(("connectionUDP direct LAN host: listening localPort=" +
			  std::to_string(localUdpPort) +
			  " password=" + (password.empty() ? std::string("empty") : std::string("set")) +
			  "\n")
				 .c_str());

	// The host does not know its players' addresses. Whoever looks for this session gets a transport over a path of the same port.
	if (!openUdpHost())
		return false;
	std::lock_guard<std::mutex> lock(s_udpPeerMutex);
	std::unique_ptr<UdpHostPort> port(new UdpHostPort());
	if (!port->open(localUdpPort, sessionId, [sessionId, sessionKey](const std::shared_ptr<PacketLink>& path, const std::function<bool()>& closing)
		{ addUdpPeer(path, sessionId, sessionKey, closing); }))
	{
		Log(LOG_INFO) << "[coop-udp] the host's port could not be opened: localPort=" << localUdpPort << " sdl='" << SDLNet_GetError() << "'";
		s_udpHostStays = false;
		noteUdpStartFailure(localUdpPort);
		return false;
	}
	s_udpHostPort = std::move(port);
	Log(LOG_INFO) << "[coop-udp] the host's port is open: localPort=" << localUdpPort;
	return true;
}

// Direct-LAN JOIN (client): mirror of startDirectLanHost. Derives the same
// session from the shared password and dials the host directly (no rendezvous),
// so a hermetic 127.0.0.1 test can bring up the REAL UDP transport threads.
bool startDirectLanJoin(const std::string& remoteHost,
                        uint16_t remotePort,
                        uint16_t localUdpPort,
                        const std::string& playerName,
                        const std::string& password)
{
	if (localUdpPort == 0)
		localUdpPort = 3001;

	uint64_t sessionId = 0;
	std::array<unsigned char, connectionUDP::kSessionKeyBytes> sessionKey{};
	if (!deriveDirectLanSession(password, sessionId, sessionKey))
	{
		DebugLog("connectionUDP direct LAN join: failed to derive session key\n");
		onConnect = -3;
		return false;
	}

	DebugLog(("connectionUDP direct LAN join: dialing " + remoteHost + ":" +
			  std::to_string(remotePort) + " localPort=" + std::to_string(localUdpPort) +
			  "\n").c_str());

	const bool ok = startUdpPeer(remoteHost,
								 remotePort,
								 localUdpPort,
								 sessionId,
								 sessionKey,
								 false /*isHost*/,
								 playerName,
								 true /*sendInitServerWhenClient*/);
	if (!ok)
		onConnect = -3;
	return ok;
}

void lockUdpSessionWhenBothReady()
{
	for (const UdpPeer& peer : udpPeers())
		peer.transport->lockSessionToCurrentPeer();

	// Match existing TCP lobby state, so old UI/game logic sees the same state.
	connectionTCP::session.sessionLocked = true;
	connectionTCP::isPlayersReady = true;
}

void stopUdpPeer()
{
	std::lock_guard<std::mutex> lock(s_udpPeerMutex);
	stopUdpTransports();

	// Drop any queued gameplay packets from the old peer.
	// the queues still drop, but a held paused battle keeps its
	// authority (battleId, seat map, baton), as the TCP leave's spared clear does.
	clearEarlierSession();

	// Only stop the UDP transport. Do not change onConnect, coopSession,
	// server_owner or onTcpHost here. The old connectionTCP::disconnectTCP()
	// logic uses onConnect to choose between full close (-1) and remote
	// disconnect / keep-host-waiting (-2).
	s_udpEnabled = false;
}

bool startCoopUdpPeer(const std::string& remoteHost,
					  uint16_t remotePort,
					  uint16_t localPort,
					  uint64_t sessionId,
					  const std::array<unsigned char, connectionUDP::kSessionKeyBytes>& sessionKey,
					  bool isHost,
					  const std::string& playerName,
					  bool sendInitServerWhenClient)
{
	return startUdpPeer(remoteHost, remotePort, localPort, sessionId, sessionKey, isHost, playerName, sendInitServerWhenClient);
}

void lockCoopUdpSessionWhenBothReady()
{
	lockUdpSessionWhenBothReady();
}

void stopCoopUdpPeer()
{
	stopUdpPeer();
}

} 
