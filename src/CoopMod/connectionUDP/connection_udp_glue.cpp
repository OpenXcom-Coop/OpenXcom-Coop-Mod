/*
 * connectionUDP <-> connectionTCP integration glue.
 *
 * This file is intentionally written to use the existing connectionTCP state
 * instead of maintaining a second set of multiplayer variables.
 *
 * Integration model:
 *  - outgoing JSON still goes through the existing g_txQ queue
 *  - incoming ordered JSON still goes into the existing g_rxQ queue
 *  - connectionTCP::updateCoopTask() already drains g_rxQ and calls
 *    connectionTCP::onTCPMessage(stateString, obj), so UDP and TCP share the
 *    same packet execution path
 *  - static connectionTCP lobby/session variables are updated directly here
 *
 */

#include "connection_udp_glue.h"
#include "packet_link.h"
#include "../connectionTCP.h"
#include "../CoopConnectFailure.h"
#include "../CoopJson.h"
#include "../CoopThread.h"
#include "connection_rendezvous_glue.h"
#include "../BattleAuthority.h"
#include "../../Engine/Logger.h"

#include <array>
#include <atomic>
#include <chrono>
#include <cstring>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include <json/json.h>

namespace OpenXcom
{

// These are currently globals in the provided connectionTCP.cpp. They are kept
// here to avoid changing all old TCP code at once. g_txQ and g_rxQ are declared
// in connectionTCP.h, so do not redeclare them here with another type. New
// connectionTCP static state, such as connectionTCP::session.sessionLocked, is
// used directly below.
extern int onConnect;
extern bool onTcpHost;
extern bool clearPackets;
extern bool coopSession;
extern std::string current_ping;

// One UDP transport for the current 2-player session.
// If preferred, declare this as public static in connectionTCP.h:
//   static std::unique_ptr<connectionUDP> connectionUDP;
// and define it in connectionTCP.cpp instead.
static std::unique_ptr<connectionUDP> s_connectionUDP;
static std::mutex s_udpPeerMutex; // it is started by the thread that has the other player, and stopped by the game's thread
static bool s_udpEnabled = false;
static std::thread s_udpPingThread;
static std::atomic<bool> s_udpPingStop(false);

// true while this HOST holds a paused battle (peer left mid-Active, the
// authority spared and peerAbsent latched by handleUdpRemotePeerLost()/disconnectTCP()). Atomics only: safe on
// the main, ping and relist threads alike.
static bool udpPausedBattleHeld()
{
	const BattleAuthority& a = coopBattleAuthority();
	return a.hostSim.load() && a.peerAbsent.load() && a.phase.load() == CoopBattlePhase::Active;
}

static uint64_t nowMsForGlue()
{
	using namespace std::chrono;
	return static_cast<uint64_t>(duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count());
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

static void sendUdpPingNow()
{
	Json::Value ping;
	ping["type"] = "PING";
	ping["ts"] = Json::UInt64(nowMsForGlue());
	enqueueTx(jsonToCompactString(ping));
}

static void sendUdpPong(uint64_t ts)
{
	Json::Value pong;
	pong["type"] = "PONG";
	pong["ts"] = Json::UInt64(ts);
	enqueueTx(jsonToCompactString(pong));
}

static bool handleUdpInternalPingPong(const std::string& msg)
{
	// Avoid parsing every gameplay JSON message just to check for legacy
	// ping/pong packets. Most game packets use "state", not "type".
	if (msg.find("\"type\":\"PING\"") == std::string::npos &&
		msg.find("\"type\":\"PONG\"") == std::string::npos)
	{
		return false;
	}

	// What is no ping goes on to the game thread, which drops the partner for a message it cannot handle.
	Json::Value obj;
	if (!coopReadObject(msg, obj) || !obj.get("ts", Json::UInt64(0)).isUInt64())
		return false;

	if (obj["type"] == "PING")
	{
		sendUdpPong(obj.get("ts", Json::UInt64(0)).asUInt64());
		return true;
	}

	if (obj["type"] == "PONG")
	{
		const uint64_t sent = obj.get("ts", Json::UInt64(0)).asUInt64();
		if (sent != 0)
		{
			const uint64_t rtt = nowMsForGlue() - sent;
			current_ping = std::to_string(static_cast<unsigned long long>(rtt));
		}
		return true;
	}

	return false;
}

static void startUdpPingThread()
{
	s_udpPingStop.store(false);
	if (s_udpPingThread.joinable())
		s_udpPingThread.join();

	s_udpPingThread = std::thread([]()
								  {
        while (!s_udpPingStop.load())
        {
            if (s_udpEnabled && s_connectionUDP && !s_connectionUDP->isRunning())
            {
                // The UDP worker stopped by itself, usually because the peer
                // sent F_CLOSE or the socket failed. Expose the same state the
                // old TCP path used for a remote disconnect.
                s_udpEnabled = false;
                DebugLog("connectionUDP: peer disconnected / UDP worker stopped\n");
                if (s_connectionUDP->whyLinkEnded() == "daily_limit")
                    coopNoteConnectionEnd("The relay has reached today's free limit.\nIt resets at midnight UTC.");
                handleUdpRemotePeerLost();
                return;
            }

            // Do not send JSON PING/PONG through the reliable ordered gameplay
            // queue. A dropped ping packet can block later gameplay messages
            // behind reliable ordering and create visible latency spikes.
            if (s_udpEnabled && s_connectionUDP && s_connectionUDP->isRunning() && s_connectionUDP->isPeerReady())
            {
                const uint64_t rtt = s_connectionUDP->currentRttMs();
                if (rtt != 0)
                    current_ping = std::to_string(static_cast<unsigned long long>(rtt));
            }

            std::this_thread::sleep_for(std::chrono::milliseconds(1000));
        } });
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
	return s_udpEnabled && s_connectionUDP && s_connectionUDP->isRunning();
}

static std::atomic<bool> s_udpPeerStarting{false};

bool isUdpPeerStarting()
{
	return s_udpPeerStarting.load();
}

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

// Start after rendezvous has returned peer endpoint, session id and key.
// 2-player mode: playerId 1 = room creator/host, playerId 2 = joining client.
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
	std::lock_guard<std::mutex> lock(s_udpPeerMutex);
	if (cancelled && cancelled())
	{
		Log(LOG_INFO) << "[coop-udp] transport not started: this game has left";
		return false;
	}

	DebugLog(("connectionUDP: startUdpPeer remote=" +
			  remoteHost + ":" + std::to_string(remotePort) +
			  " localPort=" + std::to_string(localPort) +
			  " sessionId=" + std::to_string(sessionId) +
			  " isHost=" + std::to_string(isHost ? 1 : 0) + "\n")
				 .c_str());

	struct Starting
	{
		Starting() { s_udpPeerStarting.store(true); }
		~Starting() { s_udpPeerStarting.store(false); }
	} starting;

	stopUdpPingThread();

	if (s_connectionUDP)
		s_connectionUDP->stop();

	// Start every UDP session with clean shared packet queues.
	// This prevents stale packets from a previous host/client session from
	// being delivered after a new peer joins.
	// the relist rejoin still drops the old peer's queues, but a held
	// paused battle keeps its authority, so offerRejoinBattle() finds it still paused.
	clearNetworkSessionQueues(!udpPausedBattleHeld());

	s_connectionUDP.reset(new connectionUDP());
	coopNoteConnectionEnd(std::string());

	connectionUDP::Config cfg;
	cfg.localPort = localPort;
	cfg.remoteHost = remoteHost;
	cfg.remotePort = remotePort;
	cfg.sessionId = sessionId;
	cfg.localPlayerId = isHost ? 1u : 2u;
	cfg.remotePlayerId = isHost ? 2u : 1u;
	cfg.sessionKey = sessionKey;
	cfg.enablePortGuessing = true;
	cfg.portGuessRadius = 32;
	cfg.link = link;

	// TX: read exactly the same queue that TCP used, then the geoscape conflation
	// slots (the two full-state think() heartbeats bypass g_txQ; without this the
	// "time"/"target_positions" snapshots never go out over UDP, freezing the
	// host clock — see connectionTCP drainSnapshotsInto for the TCP counterpart).
	cfg.popTx = [](std::string& out) -> bool
	{
		if (g_txQ.pop(out))
			return true;
		return popSnapshot(out);
	};

	// RX: write exactly the same queue that connectionTCP::updateCoopTask()
	// already reads before calling connectionTCP::onTCPMessage(...).
	cfg.pushRx = [](std::string&& msg) -> bool
	{
		if (handleUdpInternalPingPong(msg) || isLeaveAnswer(msg))
			return true;

		return queueReceived(std::move(msg));
	};

	cfg.log = [](const std::string& s)
	{
		DebugLog(("connectionUDP: " + s + "\n").c_str());
		// the transport logs only its few state changes (start failures, the authenticated / locked
		// peer endpoint, a peer timeout) and a stall report; none reached openxcom.log before
		Log(LOG_INFO) << "[coop-udp] " << s;
	};

	if (!s_connectionUDP->start(cfg))
	{
		DebugLog("connectionUDP: start failed\n");
		// the transport's own reason goes to DebugLog only; a failed start (e.g. the local port in use)
		// sets onConnect -3 at once, which reads in openxcom.log as a partner lost with no cause
		Log(LOG_INFO) << "[coop-udp] transport start failed: role=" << (isHost ? "host" : "client") << " localPort=" << localPort
			<< " remote=" << remoteHost << ":" << remotePort << " sdl='" << SDLNet_GetError() << "'";
		{
			const std::string why = coopListenFailureText(localPort, true);
			coopNoteConnectFailure(why.empty() ? std::string("The UDP connection could not be started: ") + SDLNet_GetError() + "." : why);
		}

		s_connectionUDP.reset();
		s_udpEnabled = false;
		onConnect = -3;
		return false;
	}

	DebugLog("connectionUDP: UDP peer object started\n");
	Log(LOG_INFO) << "[coop-udp] transport started: role=" << (isHost ? "host" : "client") << " localPort=" << localPort
		<< (link ? " path=" + link->describe() : " remote=" + remoteHost + ":" + std::to_string(remotePort));

	// Reuse existing connectionTCP/global state. Do not create duplicate UDP
	// lobby variables.
	s_udpEnabled = true;
	coopSession = true;
	connectionTCP::session.role = isHost ? CoopRole::Host : CoopRole::Client;
	onTcpHost = isHost;
	onConnect = 1;

	connectionTCP::session.sessionLocked = false;
	connectionTCP::isPlayerReady = false;
	connectionTCP::isPlayersReady = false;
	connectionTCP::LobbyFileStatus = -1;
	connectionTCP::lobby_timer = -1;

	startUdpPingThread();

	// Match the old TCP client behavior. In the TCP path, the joining client
	// sends INIT_SERVER once after connecting. With UDP, wait until the peer
	// authentication/hole punching has actually completed.
	if (!isHost && sendInitServerWhenClient)
	{
		DebugLog("connectionUDP: waiting before INIT_SERVER until peer ready\n");

		coopStartDetached([playerName]()
					{
            for (int i = 0; i < 300; ++i) // 30 seconds max
            {
                if (!isConnectionUDPActive())
                {
                    DebugLog("connectionUDP: INIT_SERVER cancelled, UDP inactive\n");
                    return;
                }

                if (s_connectionUDP && s_connectionUDP->isPeerReady())
                {
                    DebugLog("connectionUDP: sending INIT_SERVER now\n");
                    enqueueInitServerPacket(playerName);
                    return;
                }

                std::this_thread::sleep_for(std::chrono::milliseconds(100));
            }

            DebugLog("connectionUDP: INIT_SERVER timeout waiting for peer ready\n"); });
	}

	return true;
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

	// Host does not know the client LAN endpoint yet. connectionUDP accepts the
	// first authenticated packet that matches sessionId/sessionKey and player ids.
	const bool ok = startUdpPeer(std::string(),
								 0,
								 localUdpPort,
								 sessionId,
								 sessionKey,
								 true,
								 playerName,
								 false);
	if (!ok)
		onConnect = -3;
	return ok;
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
	if (s_connectionUDP)
		s_connectionUDP->lockSessionToCurrentPeer();

	// Match existing TCP lobby state, so old UI/game logic sees the same state.
	connectionTCP::session.sessionLocked = true;
	connectionTCP::isPlayersReady = true;
}

void stopUdpPeer()
{
	std::lock_guard<std::mutex> lock(s_udpPeerMutex);
	stopUdpPingThread();

	if (s_connectionUDP)
	{
		s_connectionUDP->stop();
		s_connectionUDP.reset();
	}

	// Drop any queued gameplay packets from the old peer.
	// the queues still drop, but a held paused battle keeps its
	// authority (battleId, seat map, baton), as the TCP leave's spared clear does.
	clearNetworkSessionQueues(!udpPausedBattleHeld());

	// Only stop the UDP transport. Do not change onConnect, coopSession,
	// server_owner or onTcpHost here. The old connectionTCP::disconnectTCP()
	// logic uses onConnect to choose between full close (-1) and remote
	// disconnect / keep-host-waiting (-2).
	s_udpEnabled = false;
}

void clearAllReceivedUDPPackets()
{
	clearNetworkSessionQueues();

	if (s_connectionUDP)
		s_connectionUDP->clearQueues();
}

// Optional compatibility wrappers for older call sites from the previous draft.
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
