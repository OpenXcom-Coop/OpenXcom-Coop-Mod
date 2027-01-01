/*
 * Rendezvous/server-list -> connectionUDP glue.
 *
 * UI can call:
 *  - refreshServerListViaRendezvous(...)
 *  - hostListedViaRendezvous(...)
 *  - joinListedViaRendezvous(...)
 *  - startViaRendezvous(...) for manual/private room testing
 *
 * When rendezvous returns PEER_READY, this file starts the same connectionUDP
 * that writes incoming packets into the queue of the game thread (CoopLines). connectionTCP::updateCoopTask()
 * then parses those packets and calls connectionTCP::onTCPMessage(...), so UDP
 * and TCP use one packet execution path.
 */

#include "connection_rendezvous_glue.h"
#include "connection_udp_glue.h"
#include "connection_lan_discovery.h"
#include "rendezvous_config.h"
#include "room_service_client.h"
#include "../../Engine/CrossPlatform.h"
#include "../../Engine/Logger.h"
#include "../connectionTCP.h"
#include "../CoopConnectFailure.h"
#include "../CoopJson.h"
#include "../CoopPlayers.h"
#include "../CoopThread.h"
// handleUdpRemotePeerLost() below needs
// coopBattleAuthority()/isCoopBattle() for the mid-Active-battle peer-leave
// gate - the same reason connectionTCP.cpp includes this header directly.
#include "../BattleAuthority.h"
// coop: handleUdpRemotePeerLost() records a fresh battle start before its reset.
#include "../CoopHandshake.h"
#include "../CoopDelta.h" // coopTestHoldHostThreadWait()

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <fstream>
#include <mutex>
#include <string>
#include <thread>
#include <utility>
#include <vector>

namespace OpenXcom
{

extern int onConnect;
extern bool coopSession;
extern bool onTcpHost;

namespace
{
    std::mutex g_roomCloseMutex;
    bool g_roomCloseRequested = false;
    bool g_roomCloseDone = false;
    bool g_roomCloseMonitorRunning = false;
    std::atomic<unsigned> g_rendezvousCancels(0); // how often the operations were cancelled
    std::atomic<unsigned> g_relistCancels(0);     // that count when the host's relisting was last asked for
    std::atomic<bool> g_rendezvousEnded(false);   // the game ends: every operation is cancelled, also one that starts later
    std::atomic<bool> g_rendezvousFlowActive(false);

    std::string g_closeHost;
    uint16_t g_closeTcpPort = 0;
    uint16_t g_closeUdpPort = 0;
    std::string g_closeRoomId;
    std::string g_closeHostToken;
    RendezvousClient::ServerKeys g_closeKeys;

    struct LastHostConfig
    {
        bool valid = false;
        std::string rendezvousHost;
        uint16_t rendezvousTcpPort = 0;
        uint16_t rendezvousUdpPort = 0;
        std::string roomName;
        std::string roomPassword;
        std::string playerName;
        std::string region;
        std::string gameVersion;
        std::string modHash;
        bool isCampaign = false;
        bool listed = true;
        uint16_t localUdpPort = 0;
        RendezvousClient::ServerKeys keys;
    };

    std::mutex g_relistMutex;
    LastHostConfig g_lastHostConfig;
    bool g_relistInProgress = false;
    HostRoomTrouble g_hostRoomTrouble; // see hostRoomTrouble()

    std::mutex g_clientCompatMutex;
    std::string g_lastClientGameVersion;
    std::string g_lastClientModHash;

    // the last join attempt's refusal for another build version or mod list
    std::mutex g_joinRefusalMutex;
    std::string g_joinRefusalHostMods;
    bool g_joinRefusalVersionKnown = false;
    std::string g_joinRefusalHostVersion;

    // the game of the last join by address has a password, and none was given
    bool g_joinPasswordRequested = false;
    std::string g_joinPasswordAddress;
    uint16_t g_joinPasswordPort = 0;

    // the join (CoopJoin) this thread works on, 0 on every other thread
    thread_local unsigned t_join = 0;
}

// Does what changes the session. On the thread of a join only while that join is the current one: returns false when it is over.
static bool whileJoinRuns(const std::function<void()>& what)
{
    if (t_join != 0)
        return CoopJoin::whileCurrent(t_join, what);
    what();
    return true;
}

// Runs one join on a thread of its own.
static void startJoin(std::function<bool()> join, RendezvousBoolCallback callback)
{
    const unsigned attempt = CoopJoin::begin();
    coopStartDetached([attempt, join, callback]() {
        t_join = attempt;
        const bool ok = join();
        if (callback)
            callback(ok);
    });
}

std::string lastJoinRefusalHostMods()
{
    std::lock_guard<std::mutex> lock(g_joinRefusalMutex);
    return g_joinRefusalHostMods;
}

bool lastJoinRefusalHostVersion(std::string& version)
{
    std::lock_guard<std::mutex> lock(g_joinRefusalMutex);
    version = g_joinRefusalHostVersion;
    return g_joinRefusalVersionKnown;
}

bool takeJoinPasswordRequest(std::string& address, uint16_t& port)
{
    std::lock_guard<std::mutex> lock(g_joinRefusalMutex);
    const bool requested = g_joinPasswordRequested;
    g_joinPasswordRequested = false;
    address = g_joinPasswordAddress;
    port = g_joinPasswordPort;
    return requested;
}

// A join attempt starts: no refusal yet. False if it is over already.
static bool clearJoinRefusal()
{
    return whileJoinRuns([]() {
        coopTakeConnectFailure(); // a new join attempt: drop any failure reason no dialog showed
        std::lock_guard<std::mutex> lock(g_joinRefusalMutex);
        g_joinRefusalHostMods.clear();
        g_joinRefusalVersionKnown = false;
        g_joinRefusalHostVersion.clear();
        g_joinPasswordRequested = false;
    });
}

// The same for a join that goes through the rendezvous server.
static bool startJoinFlow()
{
    return whileJoinRuns([]() { g_rendezvousFlowActive.store(true); }) && clearJoinRefusal();
}

static void endJoinFlow()
{
    whileJoinRuns([]() { g_rendezvousFlowActive.store(false); });
}

// Refused for another build version or mod list. The host's build version and
// mod list are stored before onConnect turns -4, which is when the main thread
// reads them.
static void refuseJoinAsIncompatible(const std::string& hostVersion, const std::string& hostMods)
{
    whileJoinRuns([&]() {
        {
            std::lock_guard<std::mutex> lock(g_joinRefusalMutex);
            g_joinRefusalHostMods = hostMods;
            g_joinRefusalVersionKnown = true;
            g_joinRefusalHostVersion = hostVersion;
        }
        g_rendezvousFlowActive.store(false);
        onConnect = -4;
    });
}

// The game has a password, and the player who typed its address was not asked for one yet: the main thread asks.
static void requestJoinPassword(const std::string& address, uint16_t port)
{
    whileJoinRuns([&]() {
        {
            std::lock_guard<std::mutex> lock(g_joinRefusalMutex);
            g_joinPasswordRequested = true;
            g_joinPasswordAddress = address;
            g_joinPasswordPort = port;
        }
        g_rendezvousFlowActive.store(false);
        onConnect = -5;
    });
}

HostRoomTrouble hostRoomTrouble()
{
    std::lock_guard<std::mutex> lock(g_relistMutex);
    return g_hostRoomTrouble;
}

static void setHostRoomTrouble(const HostRoomTrouble& trouble)
{
    std::lock_guard<std::mutex> lock(g_relistMutex);
    g_hostRoomTrouble = trouble;
}

bool isRendezvousConnectionActive()
{
    return g_rendezvousFlowActive.load();
}

bool probeRendezvousServer(size_t serverIndex,
                           uint32_t timeoutMs,
                           std::vector<RendezvousClient::RoomInfo>* outRooms,
                           std::string* error)
{
    BuiltInRendezvousConfig cfg;
    RendezvousClient::ServerKeys keys;
    if (!getRendezvousServerConfig(serverIndex, cfg, keys, error))
        return false;

    RendezvousClient::ListConfig lc;
    lc.serverHost = cfg.host;
    addRoomServiceSettings(lc);
    lc.serverTcpPort = cfg.tcpPort;
    lc.serverUdpPort = cfg.udpPort;
    lc.keys = keys;
    lc.timeoutMs = timeoutMs;
    lc.gameVersion = cfg.gameVersion;
    lc.modHash = std::string();
    lc.compatibleOnly = false;
    lc.log = [](const std::string& s) {
        DebugLog(("Rendezvous probe: " + s + "\n").c_str());
    };
    // Deliberately no cancelRequested: a health probe is independent of the
    // main coop flow's cancel state.

    std::vector<RendezvousClient::RoomInfo> rooms;
    if (!RendezvousClient::listRooms(lc, rooms, error))
        return false;

    if (outRooms)
        *outRooms = std::move(rooms);
    return true;
}

void probeAllRendezvousServersAsync(uint32_t timeoutMs, RendezvousProbeCallback callback)
{
    const size_t count = getRendezvousServerCount();
    for (size_t i = 0; i < count; ++i)
    {
        coopStartDetached([i, timeoutMs, callback]() {
            RendezvousProbeResult res;
            res.index = i;
            std::string err;
            std::vector<RendezvousClient::RoomInfo> rooms;
            res.online = probeRendezvousServer(i, timeoutMs, &rooms, &err);
            if (res.online)
                res.rooms = std::move(rooms);
            if (callback)
                callback(res);
        });
    }
}

static bool readKeyFile(const std::string& path, unsigned char* out, size_t n)
{
    std::ifstream f = CrossPlatform::openInput(path);
    if (!f)
        return false;
    f.read(reinterpret_cast<char*>(out), static_cast<std::streamsize>(n));
    return f.gcount() == static_cast<std::streamsize>(n);
}

static bool loadPinnedServerKeys(const std::string& serverBoxPublicKeyPath,
                                 const std::string& serverSignPublicKeyPath,
                                 RendezvousClient::ServerKeys& keys)
{
    return readKeyFile(serverBoxPublicKeyPath, keys.serverBoxPublicKey.data(), keys.serverBoxPublicKey.size()) &&
           readKeyFile(serverSignPublicKeyPath, keys.serverSignPublicKey.data(), keys.serverSignPublicKey.size());
}

// Tells an operation that starts now whether it was cancelled since. An operation that starts later does not undo that.
static std::function<bool()> cancelledFromNowOn()
{
    const unsigned before = g_rendezvousCancels.load();
    const unsigned join = t_join; // a join may have been cancelled before it got here
    return [before, join]() {
        return g_rendezvousEnded.load() || g_rendezvousCancels.load() != before || (join != 0 && !CoopJoin::isCurrent(join));
    };
}

static void fillCommon(RendezvousClient::CommonConfig& cfg,
                       const std::string& rendezvousHost,
                       uint16_t rendezvousTcpPort,
                       uint16_t rendezvousUdpPort,
                       const RendezvousClient::ServerKeys& keys)
{
    cfg.serverHost = rendezvousHost;
    addRoomServiceSettings(cfg);
    cfg.serverTcpPort = rendezvousTcpPort;
    cfg.serverUdpPort = rendezvousUdpPort;
    cfg.keys = keys;
    cfg.timeoutMs = 30000;
    cfg.cancelRequested = cancelledFromNowOn();
    cfg.log = [](const std::string& s) {
        DebugLog(("Rendezvous: " + s + "\n").c_str());
        Log(LOG_INFO) << "[coop-rooms] " << s; // a few lines for each room and join, and no address
    };
}

static const char* const NO_LOCAL_PORT = "could not open local UDP socket for rendezvous registration";

// The rendezvous client error of a server that cannot be reached.
static bool isServerUnreachable(const std::string& err)
{
    return err == "could not resolve rendezvous TCP host" || err == "could not resolve rendezvous UDP host"
        || err == "could not connect to rendezvous TCP server" || err == "the matchmaking server ended the connection"
        || err.find("timed out") != std::string::npos;
}

// Plain words for a rendezvous client error, for the failure dialogs. `localUdpPort` is the
// port this machine asked for (0 = any), used to explain a local socket that would not open.
static std::string rendezvousFailureText(const std::string& err, int localUdpPort)
{
    if (err == "room full") // the old server's words
        return RoomService::GAME_FULL;
    if (!err.empty() && err.back() == '.') // the game's own words for the player
        return err;
    if (err == NO_LOCAL_PORT)
    {
        const std::string why = coopListenFailureText(localUdpPort, true);
        return why.empty() ? "The local UDP port could not be opened (" + err + ")." : why;
    }
    if (err.compare(0, RoomService::ROOM_LOST.size(), RoomService::ROOM_LOST) == 0)
    {
        return "The connection to the matchmaking server was lost, and nobody can find your game any more ("
            + err.substr(RoomService::ROOM_LOST.size()) + "). Check the internet connection and host again,"
            " or use VISIBILITY: PRIVATE (TCP) with a direct IP address.";
    }
    if (isServerUnreachable(err))
    {
        return "The matchmaking server could not be reached (" + err + "). Check the internet connection,"
            " or use VISIBILITY: PRIVATE (TCP) with a direct IP address.";
    }
    if (err == RoomService::RELAY_FULL)
    {
        return "No direct connection was possible, and the relay has reached today's free limit. It resets at"
            " midnight UTC. Use VISIBILITY: PRIVATE (TCP) with a direct IP address, or try again tomorrow.";
    }
    if (err == RoomService::NO_ANSWER || err == RoomService::NO_PATH)
    {
        return "The host could not be reached (" + err + "). Try again, or ask the host for"
            " VISIBILITY: PRIVATE (TCP) and join by IP address.";
    }
    return "The matchmaking server answered: " + err + ".";
}

// The same for the host's dialog, which has a heading of its own for a game that never opened.
static std::string hostingFailureText(const std::string& err, int localUdpPort)
{
    const bool lost = err.compare(0, RoomService::ROOM_LOST.size(), RoomService::ROOM_LOST) == 0;
    return (lost ? "Your game is no longer open.\n\n" : "") + rendezvousFailureText(err, localUdpPort);
}

// The same for the window in which a running game waits for its second player. It advises only what the host can do
// there: the port and the visibility are chosen in the host window.
static HostRoomTrouble waitingHostTrouble(const std::string& err, int localUdpPort)
{
    if (err == NO_LOCAL_PORT)
    {
        bool usedByOther = false;
        coopListenFailureText(localUdpPort, true, &usedByOther);
        return {usedByOther ? "STR_COOP_NO_ROOM_PORT_IN_USE" : "STR_COOP_NO_ROOM_PORT", std::to_string(localUdpPort)};
    }
    if (err.compare(0, RoomService::ROOM_LOST.size(), RoomService::ROOM_LOST) == 0)
        return {"STR_COOP_NO_ROOM_SERVER_SILENT", err.substr(RoomService::ROOM_LOST.size())};
    if (isServerUnreachable(err))
        return {"STR_COOP_NO_ROOM_SERVER_SILENT", err};
    return {"STR_COOP_NO_ROOM_REFUSED", err};
}

static void setOnConnectFromRendezvousJoinError(const std::string& err)
{
    if (err == "wrong room password")
    {
        onConnect = -5;
        return;
    }

    if (err == "incompatible mods")
    {
        onConnect = -4;
        return;
    }

    if (err != "rendezvous cancelled")
        coopNoteConnectFailure(rendezvousFailureText(err, 0));
    onConnect = -3;
}

// The rendezvous server refused a join as "incompatible mods" (another build
// version or mod list). Look the room up, so the incompatible-mods screen can
// name its build and list its mods; a room the list does not return leaves both
// unknown.
static void rememberRefusedRoom(const RendezvousClient::CommonConfig& joinCfg, const std::string& roomId)
{
    RendezvousClient::ListConfig lc;
    static_cast<RendezvousClient::CommonConfig&>(lc) = joinCfg;
    lc.timeoutMs = 3000;
    lc.compatibleOnly = false;

    std::vector<RendezvousClient::RoomInfo> rooms;
    std::string err;
    std::string hostMods, hostVersion;
    bool found = false;
    if (RendezvousClient::listRooms(lc, rooms, &err))
    {
        for (const auto& room : rooms)
        {
            if (room.roomId == roomId)
            {
                hostMods = room.modHash;
                hostVersion = room.gameVersion;
                found = true;
                break;
            }
        }
    }
    whileJoinRuns([&]() {
        std::lock_guard<std::mutex> lock(g_joinRefusalMutex);
        g_joinRefusalHostMods = hostMods;
        g_joinRefusalVersionKnown = found;
        g_joinRefusalHostVersion = hostVersion;
    });
}

static void clearRendezvousFlowAfterFailedJoin(const std::string& err)
{
    // A failed client join attempt must not leave disconnectTCP() thinking
    // this process still owns a rendezvous/server-list flow.
    whileJoinRuns([&]() {
        g_rendezvousFlowActive.store(false);
        setOnConnectFromRendezvousJoinError(err);
    });
}

static void rememberClientCompatibility(const std::string& gameVersion, const std::string& modHash)
{
    std::lock_guard<std::mutex> lock(g_clientCompatMutex);
    g_lastClientGameVersion = gameVersion;
    g_lastClientModHash = modHash;
}

static std::string lastClientModHash()
{
    std::lock_guard<std::mutex> lock(g_clientCompatMutex);
    return g_lastClientModHash;
}

static bool startUdpFromRendezvousResult(const RendezvousClient::Result& rv,
                                         const std::string& playerName,
                                         const std::function<bool()>& cancelled)
{
    const bool isHost = rv.localPlayerId == 1;
    bool started = false;
    whileJoinRuns([&]() {
        started = startUdpPeer(rv.remoteHost,
                               rv.remotePort,
                               rv.localPort,
                               rv.sessionId,
                               rv.sessionKey,
                               isHost,
                               playerName,
                               true,
                               rv.link,
                               cancelled);
    });
    return started;
}

static bool loadBuiltInKeysOrFail(RendezvousClient::ServerKeys& keys)
{
    std::string err;
    if (!loadBuiltInRendezvousKeys(keys, &err))
    {
        DebugLog(("Rendezvous built-in key load failed: " + err + "\n").c_str());
        whileJoinRuns([]() { onConnect = -3; });
        return false;
    }
    return true;
}

static uint16_t normalizeHostLocalUdpPortForLanDiscovery(uint16_t localUdpPort)
{
    // lanDiscoveryPort() is reserved for LAN discovery. If the host explicitly
    // tries to use that same port for the game transport, move the game UDP
    // port by one so the discovery responder can keep listening.
    if (localUdpPort == lanDiscoveryPort())
    {
        const uint16_t fallback = static_cast<uint16_t>(lanDiscoveryPort() + 1);
        DebugLog(("LAN discovery: UDP " + std::to_string(lanDiscoveryPort()) +
                  " is reserved; using game UDP port " + std::to_string(fallback) +
                  " instead\n").c_str());
        return fallback;
    }
    return localUdpPort;
}

// In a room that ends with its first player.
static uint32_t onlyTheHost() { return 1; }

static void publishLanRoomForDiscovery(const std::string& roomId,
                                       const std::string& roomName,
                                       const std::string& hostName,
                                       const std::string& region,
                                       bool passwordRequired,
                                       const std::string& gameVersion,
                                       const std::string& modHash,
                                       bool isCampaign,
                                       uint32_t desiredPlayers,
                                       uint16_t localUdpPort,
                                       const std::function<uint32_t()>& players,
                                       const std::function<bool()>& cancelled)
{
    if (roomId.empty() || localUdpPort == 0)
        return;

    RendezvousClient::RoomInfo room;
    room.roomId = roomId;
    room.name = roomName;
    room.hostName = hostName.empty() ? std::string("Host") : hostName;
    room.region = region.empty() ? std::string("LAN") : region;
    room.maxPlayers = desiredPlayers == 0 ? 2 : desiredPlayers;
    room.locked = false;
    room.passwordRequired = passwordRequired;
    room.isCampaign = isCampaign;
    room.gameVersion = gameVersion;
    room.modHash = modHash;
    room.isLan = true;
    room.lanPort = localUdpPort;

    startLanDiscoveryHost(room, players, cancelled);
    DebugLog(("LAN discovery: advertising room " + roomId + " on UDP " +
              std::to_string(lanDiscoveryPort()) + ", game UDP port " +
              std::to_string(localUdpPort) + "\n").c_str());
}



static bool closeListedRoomNow(uint32_t timeoutMs = 5000);
static void noteHostRoom(const std::string& rendezvousHost,
                         uint16_t rendezvousTcpPort,
                         uint16_t rendezvousUdpPort,
                         const RendezvousClient::ServerKeys& keys,
                         const std::string& roomId,
                         const std::string& hostToken);
static void rememberHostRoomForClose(const std::string& rendezvousHost,
                                     uint16_t rendezvousTcpPort,
                                     uint16_t rendezvousUdpPort,
                                     const RendezvousClient::ServerKeys& keys,
                                     const RendezvousClient::Result& rv);


static void rememberLastHostConfig(const std::string& rendezvousHost,
                                   uint16_t rendezvousTcpPort,
                                   uint16_t rendezvousUdpPort,
                                   const std::string& roomName,
                                   const std::string& roomPassword,
                                   const std::string& playerName,
                                   const std::string& region,
                                   const std::string& gameVersion,
                                   const std::string& modHash,
                                   bool isCampaign,
                                   bool listed,
                                   uint16_t localUdpPort,
                                   const RendezvousClient::ServerKeys& keys)
{
    std::lock_guard<std::mutex> lock(g_relistMutex);
    g_lastHostConfig.valid = true;
    g_lastHostConfig.rendezvousHost = rendezvousHost;
    g_lastHostConfig.rendezvousTcpPort = rendezvousTcpPort;
    g_lastHostConfig.rendezvousUdpPort = rendezvousUdpPort;
    g_lastHostConfig.roomName = roomName;
    g_lastHostConfig.roomPassword = roomPassword;
    g_lastHostConfig.playerName = playerName;
    g_lastHostConfig.region = region;
    g_lastHostConfig.gameVersion = gameVersion;
    g_lastHostConfig.modHash = modHash;
    g_lastHostConfig.isCampaign = isCampaign;
    g_lastHostConfig.listed = listed;
    g_lastHostConfig.localUdpPort = localUdpPort;
    g_lastHostConfig.keys = keys;
}

// The host has no room any more and opens none: nobody finds it on the local network, and there is none to close.
static void forgetHostRoom()
{
    stopLanDiscoveryHost();
    std::lock_guard<std::mutex> lock(g_roomCloseMutex);
    g_roomCloseRequested = false;
    g_closeRoomId.clear();
}

// The campaign or the battle goes on and waits for the second player, who can only come back through a room.
static bool gameGoesOnWithoutPeer()
{
    return coopBattleAuthority().peerAbsent.load() || CoopHandshake::coopStageWaitsForPeer()
        || (connectionTCP::session.lobbyClosed && connectionTCP::session.lobbyMode != 0);
}

static void resetLobbyStateAfterRemoteDisconnect()
{
    // Remote player is gone. The old TCP disconnect branch will keep the host
    // alive, but the previous ready/locked state is no longer valid.
    connectionTCP::session.sessionLocked = false;
    connectionTCP::isPlayerReady = false;
    connectionTCP::isPlayersReady = false;
    connectionTCP::LobbyFileStatus = -1;
    connectionTCP::lobby_timer = -1;
}

static void reopenHostRoomAfterRemoteDisconnectAsync()
{
    LastHostConfig cfgCopy;
    {
        std::lock_guard<std::mutex> lock(g_relistMutex);
        // One lost partner can ask twice, from the UDP thread and from the main thread, with a cancel in between: the
        // relisting that runs goes on for the second one.
        g_relistCancels = g_rendezvousCancels.load();
        if (!g_lastHostConfig.valid || g_relistInProgress)
            return;

        cfgCopy = g_lastHostConfig;
        g_relistInProgress = true;
    }

    const std::function<bool()> cancelled = []() {
        return g_rendezvousEnded.load() || g_rendezvousCancels.load() != g_relistCancels.load();
    };
    coopStartDetached([cfgCopy, cancelled]() {
		// Give the old UDP socket time to close before opening a new one
		// with the same local UDP port during relist.
		std::this_thread::sleep_for(std::chrono::milliseconds(1000));
        // coop: the host gave up its role in that second - a failed co-op skirmish start
        // unwound to the main menu, whose init ended the session (MainMenuState::init: setServerOwner(false),
        // disconnectTCP(true), resetSession()). The session is over: relist nothing (no re-host behind the main menu).
        // The host may already have opened another room, which must stay the only one.
        if (cancelled() || !connectionTCP::getServerOwner())
        {
            std::lock_guard<std::mutex> lock(g_relistMutex);
            g_relistInProgress = false;
            return;
        }
        // The old full room/session cannot be listed again. Close it if it still
        // exists, then create a fresh listed room with a fresh rendezvous token.
        closeListedRoomNow();

        resetLobbyStateAfterRemoteDisconnect();
        coopSession = false;
        connectionTCP::session.role = CoopRole::Host;
        onTcpHost = true;
        onConnect = 2; // host is alive and waiting for a replacement player


        RendezvousClient::CreateRoomConfig cfg;
        fillCommon(cfg,
                   cfgCopy.rendezvousHost,
                   cfgCopy.rendezvousTcpPort,
                   cfgCopy.rendezvousUdpPort,
                   cfgCopy.keys);
        cfg.cancelRequested = cancelled;
        cfg.roomName = cfgCopy.roomName;
        cfg.playerName = cfgCopy.playerName;
        cfg.region = cfgCopy.region;
        cfg.password = cfgCopy.roomPassword;
        cfg.passwordRequired = !cfgCopy.roomPassword.empty();
        cfg.listed = cfgCopy.listed;
        cfg.isCampaign = cfgCopy.isCampaign;
        cfg.gameVersion = cfgCopy.gameVersion;
        cfg.modHash = cfgCopy.modHash;
        cfg.desiredPlayers = 2;
        cfg.localUdpPort = cfgCopy.localUdpPort;
        cfg.timeoutMs = 0; // wait indefinitely for a new player
        cfg.gameGoesOn = gameGoesOnWithoutPeer;
        cfg.onServerLost = [cfgCopy](const std::string& why) {
            setHostRoomTrouble(why.empty() ? HostRoomTrouble() : waitingHostTrouble(why, cfgCopy.localUdpPort));
        };
        cfg.onRoomCreated = [cfgCopy, cancelled](const std::string& roomId,
                                                 const std::string& hostToken,
                                                 uint64_t,
                                                 uint32_t,
                                                 uint16_t actualLocalUdpPort) {
            setHostRoomTrouble(HostRoomTrouble());
            RendezvousClient::Result partial;
            partial.roomId = roomId;
            partial.hostToken = hostToken;
            rememberHostRoomForClose(cfgCopy.rendezvousHost,
                                     cfgCopy.rendezvousTcpPort,
                                     cfgCopy.rendezvousUdpPort,
                                     cfgCopy.keys,
                                     partial);
            publishLanRoomForDiscovery(roomId, cfgCopy.roomName, cfgCopy.playerName, cfgCopy.region,
                                       !cfgCopy.roomPassword.empty(), cfgCopy.gameVersion,
                                       cfgCopy.modHash, cfgCopy.isCampaign, 2, actualLocalUdpPort, onlyTheHost, cancelled);
        };

        RendezvousClient::Result rv;
        std::string err;
        bool ok = RendezvousClient::createRoomAndWait(cfg, rv, &err);
        // A running game waits for its player for as long as the host likes, who reads meanwhile why nobody can join.
        while (!ok && !cancelled() && gameGoesOnWithoutPeer())
        {
            cfg.log("no room: " + err);
            forgetHostRoom();
            setHostRoomTrouble(waitingHostTrouble(err, cfg.localUdpPort));
            const auto next = std::chrono::steady_clock::now() + std::chrono::seconds(5);
            while (std::chrono::steady_clock::now() < next && !cancelled())
                std::this_thread::sleep_for(std::chrono::milliseconds(20));
            ok = !cancelled() && RendezvousClient::createRoomAndWait(cfg, rv, &err);
        }
        setHostRoomTrouble(HostRoomTrouble());
        if (!ok)
        {
            DebugLog(("Rendezvous relist after disconnect failed: " + err + "\n").c_str());
            g_rendezvousFlowActive.store(false);
            if (!cancelled())
            {
                forgetHostRoom();
                // the host sits in a lobby: -6 returns to the host window with the world kept (updateCoopTask)
                coopNoteConnectFailure("Your game is no longer open.\n\n" + rendezvousFailureText(err, cfg.localUdpPort));
                onConnect = -6;
            }

            std::lock_guard<std::mutex> lock(g_relistMutex);
            g_relistInProgress = false;
            return;
        }

        DebugLog(("Rendezvous relist got new peer, room=" + rv.roomId + "\n").c_str());
        const bool udpOk = startUdpFromRendezvousResult(rv, cfgCopy.playerName, cancelled);
        if (udpOk)
        {
            rememberHostRoomForClose(cfgCopy.rendezvousHost,
                                     cfgCopy.rendezvousTcpPort,
                                     cfgCopy.rendezvousUdpPort,
                                     cfgCopy.keys,
                                     rv);
        }
        else
        {
            g_rendezvousFlowActive.store(false);
        }

        std::lock_guard<std::mutex> lock(g_relistMutex);
        g_relistInProgress = false;
    });
}

static void setHostWaitingState();

// What the host's game needs of its room at the moment.
struct RoomNeed
{
    bool open = false;    // somebody can come in
    bool running = false; // the game goes on without a player who belongs to it
    uint32_t places = 0;

    bool operator==(const RoomNeed& other) const
    {
        return open == other.open && running == other.running && places == other.places;
    }
};

static RoomNeed roomNeed()
{
    const bool lobby = !connectionTCP::session.lobbyClosed && !connectionTCP::session.sessionLocked;
    const bool started = CoopPlayersKeeper::hasStarted();
    RoomNeed need;
    need.open = lobby || (started && !CoopPlayers::missing().empty());
    if (!need.open)
        return need;
    need.running = started && gameGoesOnWithoutPeer();
    need.places = started ? static_cast<uint32_t>(std::max<int>(2, CoopPlayers::count())) : static_cast<uint32_t>(COOP_MAX_SEATS);
    return need;
}

// The host's game refuses a player before any address is passed on. "" = the player can come in.
static std::string roomRefusal(const std::string& name)
{
    switch (CoopPlayersKeeper::refusalFor(name))
    {
    case CoopRefusal::None: return std::string();
    case CoopRefusal::NoName: return RoomService::NO_NAME;
    case CoopRefusal::NameInUse: return RoomService::NAME_IN_USE;
    case CoopRefusal::NotInCampaign: return RoomService::NOT_IN_CAMPAIGN;
    case CoopRefusal::Started: return RoomService::HAS_STARTED;
    default: return RoomService::IS_FULL;
    }
}

// Keeps the host's game open at the room service until the host leaves: one room for the whole lobby, and one for each
// time that a player of the running game is missing. Every player gets a connection of its own. False = the host has left,
// or there is no room and nobody here who plays on without one.
static bool keepHostRoom(const LastHostConfig& host, const std::function<bool()>& cancelled)
{
    const auto guests = std::make_shared<RoomService::Guests>();
    const auto pause = [&cancelled](uint32_t ms, const std::function<bool()>& over) {
        const auto end = std::chrono::steady_clock::now() + std::chrono::milliseconds(ms);
        while (std::chrono::steady_clock::now() < end && !cancelled() && !over())
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
    };

    // The lobby opens right after this. Until then a loaded game looks like one that goes on without its players.
    pause(2000, []() { return !connectionTCP::session.lobbyClosed; });
    while (!cancelled())
    {
        const RoomNeed need = roomNeed();
        const auto needChanged = [need]() { return !(roomNeed() == need); };
        if (!need.open)
        {
            setHostRoomTrouble(HostRoomTrouble());
            pause(1000, needChanged);
            continue;
        }

        RoomService::KeepRoomConfig cfg;
        fillCommon(cfg, host.rendezvousHost, host.rendezvousTcpPort, host.rendezvousUdpPort, host.keys);
        cfg.cancelRequested = [cancelled, needChanged]() { return cancelled() || needChanged(); };
        cfg.roomName = host.roomName;
        cfg.playerName = host.playerName;
        cfg.region = host.region;
        cfg.password = host.roomPassword;
        cfg.passwordRequired = !host.roomPassword.empty();
        cfg.listed = host.listed;
        cfg.isCampaign = host.isCampaign;
        cfg.gameVersion = host.gameVersion;
        cfg.modHash = host.modHash;
        cfg.desiredPlayers = need.places;
        cfg.localUdpPort = host.localUdpPort;
        cfg.timeoutMs = 0; // for as long as the host likes
        cfg.guests = guests;
        cfg.running = need.running;
        if (need.running)
            cfg.gameGoesOn = gameGoesOnWithoutPeer;
        cfg.refusal = roomRefusal;
        cfg.onArrived = [cancelled](const RendezvousClient::Result& player) {
            addUdpPeer(player.link, player.sessionId, player.sessionKey, cancelled);
        };
        cfg.onServerLost = [&host](const std::string& why) {
            setHostRoomTrouble(why.empty() ? HostRoomTrouble() : waitingHostTrouble(why, host.localUdpPort));
        };
        cfg.onRoomCreated = [&](const std::string& roomId, const std::string& hostToken, uint64_t, uint32_t, uint16_t port) {
            setHostRoomTrouble(HostRoomTrouble());
            {
                std::lock_guard<std::mutex> lock(g_roomCloseMutex);
                noteHostRoom(host.rendezvousHost, host.rendezvousTcpPort, host.rendezvousUdpPort, host.keys, roomId, hostToken);
            }
            publishLanRoomForDiscovery(roomId, host.roomName, host.playerName, host.region, cfg.passwordRequired,
                                       host.gameVersion, host.modHash, host.isCampaign, need.places, port,
                                       [guests]() { return 1 + guests->count(); }, cancelled);
        };

        std::string err;
        RoomService::keepRoom(cfg, &err);
        if (cancelled())
            break;
        forgetHostRoom();
        if (needChanged())
            continue;
        cfg.log("no room: " + err);
        if (gameGoesOnWithoutPeer() || guests->count() > 0)
        {
            // Those who are here play on for as long as they like. The host reads meanwhile why nobody can join.
            setHostRoomTrouble(waitingHostTrouble(err, host.localUdpPort));
            pause(5000, needChanged);
            continue;
        }
        setHostRoomTrouble(HostRoomTrouble());
        g_rendezvousFlowActive.store(false);
        // nobody is here: -6 returns to the host window with the world kept (updateCoopTask)
        coopNoteConnectFailure(hostingFailureText(err, host.localUdpPort));
        onConnect = -6;
        return false;
    }
    setHostRoomTrouble(HostRoomTrouble());
    return false;
}

static void setHostWaitingState()
{
    // Host button was pressed and the room is being listed / waiting.
    // Keep the old UI state as connected enough for LobbyMenu (onConnect = 1),
    // but do NOT mark coopSession true yet. coopSession becomes true only
    // after PEER_READY arrives and startUdpPeer(...) successfully starts the
    // real UDP peer connection.
    g_rendezvousFlowActive.store(true);
    coopSession = false;
    connectionTCP::session.role = CoopRole::Host;
    onTcpHost = true;
    onConnect = 1;

    connectionTCP::session.sessionLocked = false;
    connectionTCP::isPlayerReady = false;
    connectionTCP::isPlayersReady = false;
    connectionTCP::LobbyFileStatus = -1;
    connectionTCP::lobby_timer = -1;
}

static bool closeListedRoomNow(uint32_t timeoutMs)
{
    RendezvousClient::RoomControlConfig cfg;
    {
        std::lock_guard<std::mutex> lock(g_roomCloseMutex);
        if (g_roomCloseDone || g_closeRoomId.empty() || g_closeHostToken.empty())
            return g_roomCloseDone;

        cfg.serverHost = g_closeHost;
        addRoomServiceSettings(cfg);
        cfg.serverTcpPort = g_closeTcpPort;
        cfg.serverUdpPort = g_closeUdpPort;
        cfg.keys = g_closeKeys;
        cfg.timeoutMs = timeoutMs;
        cfg.roomId = g_closeRoomId;
        cfg.hostToken = g_closeHostToken;
        cfg.log = [](const std::string& s) {
            DebugLog(("Rendezvous: " + s + "\n").c_str());
        };
    }

    std::string err;
    const bool ok = RendezvousClient::closeRoom(cfg, &err);
    {
        std::lock_guard<std::mutex> lock(g_roomCloseMutex);
        if (ok)
        {
            g_roomCloseDone = true;
            g_roomCloseRequested = false;
            stopLanDiscoveryHost();
            DebugLog("Rendezvous room closed after lobby lock\n");
        }
        else
        {
            DebugLog(("Rendezvous close room failed: " + err + "\n").c_str());
        }
    }
    return ok;
}

// What closes the host's open room when the host leaves. The caller holds g_roomCloseMutex.
static void noteHostRoom(const std::string& rendezvousHost,
                         uint16_t rendezvousTcpPort,
                         uint16_t rendezvousUdpPort,
                         const RendezvousClient::ServerKeys& keys,
                         const std::string& roomId,
                         const std::string& hostToken)
{
    g_closeHost = rendezvousHost;
    g_closeTcpPort = rendezvousTcpPort;
    g_closeUdpPort = rendezvousUdpPort;
    g_closeKeys = keys;
    g_closeRoomId = roomId;
    g_closeHostToken = hostToken;
    g_roomCloseDone = false;
}

static void rememberHostRoomForClose(const std::string& rendezvousHost,
                                     uint16_t rendezvousTcpPort,
                                     uint16_t rendezvousUdpPort,
                                     const RendezvousClient::ServerKeys& keys,
                                     const RendezvousClient::Result& rv)
{
    if (rv.roomId.empty() || rv.hostToken.empty())
        return;

    {
        std::lock_guard<std::mutex> lock(g_roomCloseMutex);
        noteHostRoom(rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys, rv.roomId, rv.hostToken);
        g_roomCloseRequested = true;

        if (g_roomCloseMonitorRunning)
            return;
        g_roomCloseMonitorRunning = true;
    }

    coopStartDetached([]() {
        // The game/lobby code sets this static flag when every player has
        // clicked Ready. Only then do we close/remove the listed room from
        // the rendezvous server.
        while (true)
        {
            {
                std::lock_guard<std::mutex> lock(g_roomCloseMutex);
                if (!g_roomCloseRequested || g_roomCloseDone)
                {
                    g_roomCloseMonitorRunning = false;
                    return;
                }
            }

            if (connectionTCP::session.sessionLocked)
            {
                closeListedRoomNow();
                std::lock_guard<std::mutex> lock(g_roomCloseMutex);
                g_roomCloseMonitorRunning = false;
                return;
            }

            std::this_thread::sleep_for(std::chrono::milliseconds(250));
        }
    });
}

void endRendezvousOperations()
{
    g_rendezvousEnded.store(true); // first: what could start late looks at it under the lock that its stop takes
    stopUdpPeer();
    // An unreachable service holds the exit for this long at most.
    cancelRendezvousOperations(2000);
}

void cancelRendezvousOperations(uint32_t closeWithinMs)
{
    ++g_rendezvousCancels;
    stopLanDiscoveryHost();

    // If the host has already received CREATE_ROOM_OK while waiting for a
    // second player, close/remove the room from the rendezvous list.
    closeListedRoomNow(closeWithinMs);

    {
        std::lock_guard<std::mutex> lock(g_roomCloseMutex);
        g_roomCloseRequested = false;
        g_roomCloseMonitorRunning = false;
    }
}

void disconnectRendezvousUdp(bool ownLeave)
{
    // connectionTCP::disconnectTCP() is still shared by the old TCP-only path
    // and the rendezvous/UDP path. If this process is not currently using
    // rendezvous/server-list flow and no UDP peer is running, do not touch
    // rendezvous room state, LAN discovery or UDP state.
    if (!g_rendezvousFlowActive.load() && !isConnectionUDPActive())
        return;

    // connectionTCP::disconnectTCP() decides the branch from the current
    // onConnect value. Do not overwrite full-close state here.
    const bool hostFullDisconnect = connectionTCP::getServerOwner() && onConnect == -1;
    // A host that leaves in the moment in which the other player is lost opens no room for the next one.
    const bool remotePeerLeftHostAlive = !ownLeave && connectionTCP::getServerOwner() && onConnect == -2;

    if (remotePeerLeftHostAlive && udpHostStays())
    {
        // what brings the players goes on
        resetLobbyStateAfterRemoteDisconnect();
        coopSession = false;
        return;
    }

    cancelRendezvousOperations();
    stopUdpPeer();

    if (hostFullDisconnect)
    {
        g_rendezvousFlowActive.store(false);
        connectionTCP::session.role = CoopRole::None;
        onTcpHost = false;
        coopSession = false;
        return;
    }

    if (remotePeerLeftHostAlive)
    {
        // Host stays in the rendezvous/server-list flow and relists for a new
        // player, so keep g_rendezvousFlowActive true.
        g_rendezvousFlowActive.store(true);
        resetLobbyStateAfterRemoteDisconnect();
        coopSession = false;
        // connectionTCP::disconnectTCP() may turn -2 into 2. If it does not,
        // the relist worker will still expose waiting state before it creates
        // the fresh listed room.
        reopenHostRoomAfterRemoteDisconnectAsync();
        return;
    }

    // Client disconnect or any non-host rendezvous disconnect.
    if (!connectionTCP::getServerOwner())
        g_rendezvousFlowActive.store(false);
}

void handleUdpRemotePeerLost()
{
    // coop: a rejoiner lost during its in-memory rejoin handshake keeps the pause - the UDP twin
    // of connectionTCP::disconnectTCP()'s rejoinLost (the spare below, then the pause restored). Read before the clear.
    const bool udpRejoinLost = connectionTCP::getServerOwner() && onConnect != -1 && CoopHandshake::coopHostRejoinPending();

    // The UDP twin of
    // connectionTCP::disconnectTCP()'s host branch: a mid-`Active`-battle
    // peer loss on the HOST keeps the co-op battle authority ALIVE instead
    // of tearing it down to Idle. Must be read BEFORE clearNetworkSessionQueues()
    // below (it decides that call's resetAuthority argument) and BEFORE
    // onConnect is overwritten a few lines down. isCoopBattle() is
    // getCoopStatic() (onConnect==1, still true on every path that reaches
    // this function while a battle is live) && phase==Active - exactly the
    // mid-Active-battle condition the pause needs.
    const bool sparePeerAbsentUdp =
        connectionTCP::getServerOwner()
        && onConnect != -1
        && (isCoopBattle() || udpRejoinLost)
        && !connectionTCP::campaignEnded();

    // Drop packets from the old peer before the host relists or the client
    // returns to menus. This matches a fresh process start more closely.
    // resetAuthority=false on the mid-Active-battle spare path
    // (see sparePeerAbsentUdp above). stopUdpPeer()'s
    // later clear keeps the authority too while udpPausedBattleHeld().
    // The UDP twin of disconnectTCP()'s battle_leave peek. A
    // battle_leave still queued (mutex-guarded) would be wiped by the
    // clear below before onTCPMessage() saw it: read it on the way past.
    if (sparePeerAbsentUdp)
        readWaitingLeave();
    // coop: record a fresh co-op battle start in flight before the clear below resets
    // it, so the main thread's disconnectTCP() still unwinds it as a failed start (the TCP path reads it before its reset).
    if (connectionTCP::getServerOwner() && onConnect != -1)
        CoopHandshake::latchFreshStartLostUdp();
    // A client resets only the packet queues here (this can be the UDP ping
    // thread): its battle state is the main thread's, and the main thread's
    // disconnectTCP resets it once it sees onConnect -2 below.
    if (connectionTCP::getServerOwner())
        clearNetworkSessionQueues(!sparePeerAbsentUdp);
    else
        clearNetworkTransportQueues();
    if (sparePeerAbsentUdp)
    {
        coopBattleAuthority().peerAbsent = true;
        if (udpRejoinLost)
            CoopHandshake::coopRestorePauseAfterLostRejoin(); // coop
    }

    // Called by connectionUDP glue when the UDP worker stops by itself. This
    // covers both a graceful F_CLOSE and a forced client shutdown detected by
    // UDP timeout. Do not call disconnectRendezvousUdp() here because this may
    // run from the UDP monitor thread; stopUdpPeer() would try to join itself.
    if (connectionTCP::getServerOwner() && onConnect != -1)
    {
        if (udpHostStays())
        {
            // The next player comes the same way as this one did.
            onConnect = -2;
            resetLobbyStateAfterRemoteDisconnect();
            coopSession = false;
            return;
        }
        // Host stays alive and relists the room for another player.
        g_rendezvousFlowActive.store(true);
        onConnect = -2;
        resetLobbyStateAfterRemoteDisconnect();
        coopSession = false;
        reopenHostRoomAfterRemoteDisconnectAsync();
        return;
    }

    if (!connectionTCP::getServerOwner() && onConnect != -1)
    {
        // Client lost the host/peer. This is a remote loss, not a user-requested
        // full host shutdown, and the client's rendezvous flow is over.
        g_rendezvousFlowActive.store(false);
        onConnect = -2;
        coopSession = false;
    }
}



// Short UI-facing API. Uses rendezvous_config.cpp for host/ports/version/keys.
bool refreshServerListViaRendezvous(std::vector<RendezvousClient::RoomInfo>& outRooms)
{
    return refreshServerListViaRendezvous(std::string(), true, outRooms);
}

bool refreshServerListViaRendezvous(const std::string& modHash,
                                    bool compatibleOnly,
                                    std::vector<RendezvousClient::RoomInfo>& outRooms)
{
    const BuiltInRendezvousConfig cfg = getBuiltInRendezvousConfig();
    return refreshServerListViaRendezvous(cfg.host,
                                          cfg.tcpPort,
                                          cfg.udpPort,
                                          cfg.gameVersion,
                                          modHash,
                                          compatibleOnly,
                                          outRooms);
}

bool hostListedViaRendezvous(const std::string& roomName,
                             const std::string& roomPassword,
                             const std::string& playerName,
                             uint16_t localUdpPort)
{
    return hostListedViaRendezvous(roomName,
                                   roomPassword,
                                   playerName,
                                   std::string(),
                                   std::string(),
                                   true,
                                   localUdpPort);
}

bool hostListedViaRendezvous(const std::string& roomName,
                             const std::string& roomPassword,
                             const std::string& playerName,
                             const std::string& region,
                             uint16_t localUdpPort)
{
    return hostListedViaRendezvous(roomName,
                                   roomPassword,
                                   playerName,
                                   region,
                                   std::string(),
                                   true,
                                   localUdpPort);
}

bool hostListedViaRendezvous(const std::string& roomName,
                             const std::string& roomPassword,
                             const std::string& playerName,
                             const std::string& modHash,
                             bool listed,
                             uint16_t localUdpPort)
{
    return hostListedViaRendezvous(roomName,
                                   roomPassword,
                                   playerName,
                                   std::string(),
                                   modHash,
                                   listed,
                                   localUdpPort);
}

bool hostListedViaRendezvous(const std::string& roomName,
                             const std::string& roomPassword,
                             const std::string& playerName,
                             const std::string& modHash,
                             bool listed,
                             bool isCampaign,
                             uint16_t localUdpPort)
{
    return hostListedViaRendezvous(roomName,
                                   roomPassword,
                                   playerName,
                                   std::string(),
                                   modHash,
                                   listed,
                                   isCampaign,
                                   localUdpPort);
}

bool hostListedViaRendezvous(const std::string& roomName,
                             const std::string& roomPassword,
                             const std::string& playerName,
                             const std::string& region,
                             const std::string& modHash,
                             bool listed,
                             uint16_t localUdpPort)
{
    return hostListedViaRendezvous(roomName,
                                   roomPassword,
                                   playerName,
                                   region,
                                   modHash,
                                   listed,
                                   false,
                                   localUdpPort);
}

bool hostListedViaRendezvous(const std::string& roomName,
                             const std::string& roomPassword,
                             const std::string& playerName,
                             const std::string& region,
                             const std::string& modHash,
                             bool listed,
                             bool isCampaign,
                             uint16_t localUdpPort)
{
    const BuiltInRendezvousConfig cfg = getBuiltInRendezvousConfig();
    return hostListedViaRendezvous(cfg.host,
                                   cfg.tcpPort,
                                   cfg.udpPort,
                                   roomName,
                                   roomPassword,
                                   playerName,
                                   region,
                                   cfg.gameVersion,
                                   modHash,
                                   listed,
                                   isCampaign,
                                   localUdpPort);
}

bool joinListedViaRendezvous(const std::string& roomId,
                             const std::string& roomPassword,
                             const std::string& playerName,
                             uint16_t localUdpPort)
{
    return joinListedViaRendezvous(roomId,
                                   roomPassword,
                                   playerName,
                                   lastClientModHash(),
                                   localUdpPort);
}

bool joinListedViaRendezvous(const std::string& roomId,
                             const std::string& roomPassword,
                             const std::string& playerName,
                             const std::string& modHash,
                             uint16_t localUdpPort)
{
    const BuiltInRendezvousConfig cfg = getBuiltInRendezvousConfig();
    return joinListedViaRendezvous(cfg.host,
                                   cfg.tcpPort,
                                   cfg.udpPort,
                                   roomId,
                                   roomPassword,
                                   playerName,
                                   cfg.gameVersion,
                                   modHash,
                                   localUdpPort);
}

bool joinLanRoomViaRendezvous(const std::string& roomId,
                              const std::string& lanHost,
                              uint16_t lanPort,
                              const std::string& roomPassword,
                              const std::string& playerName,
                              uint16_t localUdpPort)
{
    return joinLanRoomViaRendezvous(roomId,
                                    lanHost,
                                    lanPort,
                                    roomPassword,
                                    playerName,
                                    lastClientModHash(),
                                    localUdpPort);
}

bool joinLanRoomViaRendezvous(const std::string& roomId,
                              const std::string& lanHost,
                              uint16_t lanPort,
                              const std::string& roomPassword,
                              const std::string& playerName,
                              const std::string& modHash,
                              uint16_t localUdpPort)
{
    const BuiltInRendezvousConfig cfg = getBuiltInRendezvousConfig();
    return joinLanRoomViaRendezvous(cfg.host,
                                    cfg.tcpPort,
                                    cfg.udpPort,
                                    roomId,
                                    lanHost,
                                    lanPort,
                                    roomPassword,
                                    playerName,
                                    cfg.gameVersion,
                                    modHash,
                                    localUdpPort);
}

bool joinLanRoomByAddressViaRendezvous(const std::string& hostLanIp,
                                       const std::string& roomPassword,
                                       const std::string& playerName,
                                       uint16_t localUdpPort)
{
    return joinLanRoomByAddressViaRendezvous(hostLanIp,
                                             roomPassword,
                                             playerName,
                                             lastClientModHash(),
                                             localUdpPort);
}

bool joinLanRoomByAddressViaRendezvous(const std::string& hostLanIp,
                                       const std::string& roomPassword,
                                       const std::string& playerName,
                                       const std::string& modHash,
                                       uint16_t localUdpPort)
{
    const BuiltInRendezvousConfig cfg = getBuiltInRendezvousConfig();
    if (!clearJoinRefusal())
        return false;
    coopTestHoldJoinConnectWait();

    RendezvousClient::RoomInfo room;
    if (!findLanRoomByAddress(hostLanIp, room, std::string(), std::string(), false, 750))
    {
        DebugLog(("LAN direct connect: no rendezvous LAN room found at " + hostLanIp + ":" +
                  std::to_string(lanDiscoveryPort()) + "\n").c_str());
        whileJoinRuns([&]() {
            g_rendezvousFlowActive.store(false);
            coopNoteConnectFailure("No game was found at " + hostLanIp + " on the local network. Check the IP address,"
                                   " and that the host is hosting with UDP.");
            onConnect = -3;
        });
        return false;
    }

    // another build version or mod list (an empty one included) is refused here,
    // before the rendezvous join could ask for a password
    if (!isCoopJoinCompatible(room.gameVersion, room.modHash, cfg.gameVersion, modHash))
    {
        DebugLog(("LAN direct connect: incompatible build or mods for room=" + room.roomId + "\n").c_str());
        refuseJoinAsIncompatible(room.gameVersion, room.modHash);
        return false;
    }

    DebugLog(("LAN direct connect: discovered room=" + room.roomId +
              " endpoint=" + room.lanHost + ":" + std::to_string(room.lanPort) + "\n").c_str());

    if (room.passwordRequired && roomPassword.empty())
    {
        requestJoinPassword(hostLanIp, localUdpPort);
        return false;
    }

    return joinLanRoomViaRendezvous(room.roomId,
                                    room.lanHost,
                                    room.lanPort,
                                    roomPassword,
                                    playerName,
                                    modHash,
                                    localUdpPort);
}

bool startViaRendezvous(const std::string& roomId,
                        const std::string& roomPassword,
                        const std::string& playerName,
                        uint16_t localUdpPort)
{
    const BuiltInRendezvousConfig cfg = getBuiltInRendezvousConfig();
    return startViaRendezvous(cfg.host,
                              cfg.tcpPort,
                              cfg.udpPort,
                              roomId,
                              roomPassword,
                              playerName,
                              localUdpPort);
}

static void callBoolCallback(RendezvousBoolCallback callback, bool ok)
{
    if (callback)
        callback(ok);
}

static void callListCallback(RendezvousListCallback callback,
                             bool ok,
                             std::vector<RendezvousClient::RoomInfo>&& rooms)
{
    if (callback)
        callback(ok, std::move(rooms));
}

void refreshServerListViaRendezvousAsync(RendezvousListCallback callback)
{
    refreshServerListViaRendezvousAsync(std::string(), true, std::move(callback));
}

void refreshServerListViaRendezvousAsync(const std::string& modHash,
                                         bool compatibleOnly,
                                         RendezvousListCallback callback)
{
    coopStartDetached([modHash, compatibleOnly, callback]() mutable {
        std::vector<RendezvousClient::RoomInfo> rooms;
        const bool ok = refreshServerListViaRendezvous(modHash, compatibleOnly, rooms);
        callListCallback(std::move(callback), ok, std::move(rooms));
    });
}

void hostListedViaRendezvousAsync(const std::string& roomName,
                                  const std::string& roomPassword,
                                  const std::string& playerName,
                                  uint16_t localUdpPort,
                                  RendezvousBoolCallback callback)
{
    hostListedViaRendezvousAsync(roomName,
                                 roomPassword,
                                 playerName,
                                 std::string(),
                                 localUdpPort,
                                 std::move(callback));
}

void hostListedViaRendezvousAsync(const std::string& roomName,
                                  const std::string& roomPassword,
                                  const std::string& playerName,
                                  const std::string& region,
                                  uint16_t localUdpPort,
                                  RendezvousBoolCallback callback)
{
    hostListedViaRendezvousAsync(roomName,
                                 roomPassword,
                                 playerName,
                                 region,
                                 std::string(),
                                 true,
                                 localUdpPort,
                                 std::move(callback));
}

void hostListedViaRendezvousAsync(const std::string& roomName,
                                  const std::string& roomPassword,
                                  const std::string& playerName,
                                  const std::string& modHash,
                                  bool listed,
                                  uint16_t localUdpPort,
                                  RendezvousBoolCallback callback)
{
    hostListedViaRendezvousAsync(roomName,
                                 roomPassword,
                                 playerName,
                                 std::string(),
                                 modHash,
                                 listed,
                                 localUdpPort,
                                 std::move(callback));
}

void hostListedViaRendezvousAsync(const std::string& roomName,
                                  const std::string& roomPassword,
                                  const std::string& playerName,
                                  const std::string& modHash,
                                  bool listed,
                                  bool isCampaign,
                                  uint16_t localUdpPort,
                                  RendezvousBoolCallback callback)
{
    hostListedViaRendezvousAsync(roomName,
                                 roomPassword,
                                 playerName,
                                 std::string(),
                                 modHash,
                                 listed,
                                 isCampaign,
                                 localUdpPort,
                                 std::move(callback));
}

void hostListedViaRendezvousAsync(const std::string& roomName,
                                  const std::string& roomPassword,
                                  const std::string& playerName,
                                  const std::string& region,
                                  const std::string& modHash,
                                  bool listed,
                                  uint16_t localUdpPort,
                                  RendezvousBoolCallback callback)
{
    hostListedViaRendezvousAsync(roomName,
                                 roomPassword,
                                 playerName,
                                 region,
                                 modHash,
                                 listed,
                                 false,
                                 localUdpPort,
                                 std::move(callback));
}

void hostListedViaRendezvousAsync(const std::string& roomName,
                                  const std::string& roomPassword,
                                  const std::string& playerName,
                                  const std::string& region,
                                  const std::string& modHash,
                                  bool listed,
                                  bool isCampaign,
                                  uint16_t localUdpPort,
                                  RendezvousBoolCallback callback)
{
    const BuiltInRendezvousConfig server = getBuiltInRendezvousConfig();
    if (RoomService::isAddress(server.host))
    {
        LastHostConfig host;
        host.rendezvousHost = server.host;
        host.rendezvousTcpPort = server.tcpPort;
        host.rendezvousUdpPort = server.udpPort;
        host.roomName = roomName;
        host.roomPassword = roomPassword;
        host.playerName = playerName;
        host.region = region;
        host.gameVersion = server.gameVersion;
        host.modHash = modHash;
        host.isCampaign = isCampaign;
        host.listed = listed;
        host.localUdpPort = normalizeHostLocalUdpPortForLanDiscovery(localUdpPort);

        // Before the thread starts: a host that leaves at once cancels it.
        const std::function<bool()> cancelled = cancelledFromNowOn();
        setHostWaitingState();
        openUdpHost(cancelled);
        coopStartDetached([host, cancelled, callback]() mutable {
            coopTestHoldHostThreadWait();
            callBoolCallback(std::move(callback), keepHostRoom(host, cancelled));
        });
        return;
    }

    coopStartDetached([roomName, roomPassword, playerName, region, modHash, listed, isCampaign, localUdpPort, callback]() mutable {
        coopTestHoldHostThreadWait();
        const bool ok = hostListedViaRendezvous(roomName,
                                                roomPassword,
                                                playerName,
                                                region,
                                                modHash,
                                                listed,
                                                isCampaign,
                                                localUdpPort);
        callBoolCallback(std::move(callback), ok);
    });
}

void joinListedViaRendezvousAsync(const std::string& roomId,
                                  const std::string& roomPassword,
                                  const std::string& playerName,
                                  uint16_t localUdpPort,
                                  RendezvousBoolCallback callback)
{
    joinListedViaRendezvousAsync(roomId,
                                 roomPassword,
                                 playerName,
                                 lastClientModHash(),
                                 localUdpPort,
                                 std::move(callback));
}

void joinListedViaRendezvousAsync(const std::string& roomId,
                                  const std::string& roomPassword,
                                  const std::string& playerName,
                                  const std::string& modHash,
                                  uint16_t localUdpPort,
                                  RendezvousBoolCallback callback)
{
    startJoin([=]() {
        // Intentional async delay before joining. This does not freeze the UI.
        std::this_thread::sleep_for(std::chrono::milliseconds(500));

        return joinListedViaRendezvous(roomId,
                                       roomPassword,
                                       playerName,
                                       modHash,
                                       localUdpPort);
    }, std::move(callback));
}

void joinLanRoomViaRendezvousAsync(const std::string& roomId,
                                   const std::string& lanHost,
                                   uint16_t lanPort,
                                   const std::string& roomPassword,
                                   const std::string& playerName,
                                   uint16_t localUdpPort,
                                   RendezvousBoolCallback callback)
{
    joinLanRoomViaRendezvousAsync(roomId,
                                  lanHost,
                                  lanPort,
                                  roomPassword,
                                  playerName,
                                  lastClientModHash(),
                                  localUdpPort,
                                  std::move(callback));
}

void joinLanRoomViaRendezvousAsync(const std::string& roomId,
                                   const std::string& lanHost,
                                   uint16_t lanPort,
                                   const std::string& roomPassword,
                                   const std::string& playerName,
                                   const std::string& modHash,
                                   uint16_t localUdpPort,
                                   RendezvousBoolCallback callback)
{
    startJoin([=]() {
        // Same async delay as internet join. This runs in the worker thread.
        std::this_thread::sleep_for(std::chrono::milliseconds(500));

        return joinLanRoomViaRendezvous(roomId,
                                        lanHost,
                                        lanPort,
                                        roomPassword,
                                        playerName,
                                        modHash,
                                        localUdpPort);
    }, std::move(callback));
}

void joinLanRoomByAddressViaRendezvousAsync(const std::string& hostLanIp,
                                            const std::string& roomPassword,
                                            const std::string& playerName,
                                            uint16_t localUdpPort,
                                            RendezvousBoolCallback callback)
{
    joinLanRoomByAddressViaRendezvousAsync(hostLanIp,
                                           roomPassword,
                                           playerName,
                                           lastClientModHash(),
                                           localUdpPort,
                                           std::move(callback));
}

void joinLanRoomByAddressViaRendezvousAsync(const std::string& hostLanIp,
                                            const std::string& roomPassword,
                                            const std::string& playerName,
                                            const std::string& modHash,
                                            uint16_t localUdpPort,
                                            RendezvousBoolCallback callback)
{
    startJoin([=]() {
        return joinLanRoomByAddressViaRendezvous(hostLanIp,
                                                 roomPassword,
                                                 playerName,
                                                 modHash,
                                                 localUdpPort);
    }, std::move(callback));
}

void startDirectLanHostAsync(const std::string& roomName,
                             const std::string& roomPassword,
                             const std::string& playerName,
                             const std::string& region,
                             uint16_t localUdpPort,
                             RendezvousBoolCallback callback)
{
    // Important: this no longer creates a separate password-derived direct UDP
    // session. It creates one normal rendezvous room. LAN discovery then
    // advertises that same room locally, so internet and LAN rows share one
    // roomId/sessionId/sessionKey.
    hostListedViaRendezvousAsync(roomName, roomPassword, playerName, region, localUdpPort, std::move(callback));
}

void startDirectLanHostAsync(uint16_t localUdpPort,
                             const std::string& playerName,
                             const std::string& password,
                             RendezvousBoolCallback callback)
{
    startDirectLanHostAsync(std::string("LAN Game"), password, playerName, std::string("LAN"),
                            localUdpPort, std::move(callback));
}

void startViaRendezvousAsync(const std::string& roomId,
                             const std::string& roomPassword,
                             const std::string& playerName,
                             uint16_t localUdpPort,
                             RendezvousBoolCallback callback)
{
    coopStartDetached([roomId, roomPassword, playerName, localUdpPort, callback]() mutable {
        const bool ok = startViaRendezvous(roomId,
                                           roomPassword,
                                           playerName,
                                           localUdpPort);
        callBoolCallback(std::move(callback), ok);
    });
}

// Simple API: uses public keys compiled into rendezvous_config.cpp.
bool refreshServerListViaRendezvous(const std::string& rendezvousHost,
                                    uint16_t rendezvousTcpPort,
                                    uint16_t rendezvousUdpPort,
                                    const std::string& gameVersion,
                                    const std::string& modHash,
                                    bool compatibleOnly,
                                    std::vector<RendezvousClient::RoomInfo>& outRooms)
{
    outRooms.clear();

    RendezvousClient::ServerKeys keys;
    if (!loadBuiltInKeysOrFail(keys))
        return false;

    RendezvousClient::ListConfig cfg;
    fillCommon(cfg, rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys);
    cfg.gameVersion = gameVersion;
    cfg.modHash = modHash;
    cfg.compatibleOnly = compatibleOnly;

    rememberClientCompatibility(gameVersion, modHash);

    std::string err;
    if (!RendezvousClient::listRooms(cfg, outRooms, &err))
    {
        DebugLog(("Rendezvous list failed: " + err + "\n").c_str());
        return false;
    }

    // Merge LAN discovery results into the same server list. If the same roomId
    // is found locally, the existing internet row is marked as LAN so joining
    // uses lanHost:lanPort and avoids NAT hairpin / loopback problems.
    refreshLanServerList(outRooms, gameVersion, modHash, compatibleOnly);
    return true;
}

bool hostListedViaRendezvous(const std::string& rendezvousHost,
                             uint16_t rendezvousTcpPort,
                             uint16_t rendezvousUdpPort,
                             const std::string& roomName,
                             const std::string& optionalPassword,
                             const std::string& playerName,
                             const std::string& gameVersion,
                             const std::string& modHash,
                             bool listed,
                             uint16_t localUdpPort)
{
    return hostListedViaRendezvous(rendezvousHost,
                                   rendezvousTcpPort,
                                   rendezvousUdpPort,
                                   roomName,
                                   optionalPassword,
                                   playerName,
                                   std::string(),
                                   gameVersion,
                                   modHash,
                                   listed,
                                   localUdpPort);
}

bool hostListedViaRendezvous(const std::string& rendezvousHost,
                             uint16_t rendezvousTcpPort,
                             uint16_t rendezvousUdpPort,
                             const std::string& roomName,
                             const std::string& optionalPassword,
                             const std::string& playerName,
                             const std::string& gameVersion,
                             const std::string& modHash,
                             bool listed,
                             bool isCampaign,
                             uint16_t localUdpPort)
{
    return hostListedViaRendezvous(rendezvousHost,
                                   rendezvousTcpPort,
                                   rendezvousUdpPort,
                                   roomName,
                                   optionalPassword,
                                   playerName,
                                   std::string(),
                                   gameVersion,
                                   modHash,
                                   listed,
                                   isCampaign,
                                   localUdpPort);
}

bool hostListedViaRendezvous(const std::string& rendezvousHost,
                             uint16_t rendezvousTcpPort,
                             uint16_t rendezvousUdpPort,
                             const std::string& roomName,
                             const std::string& optionalPassword,
                             const std::string& playerName,
                             const std::string& region,
                             const std::string& gameVersion,
                             const std::string& modHash,
                             bool listed,
                             uint16_t localUdpPort)
{
    return hostListedViaRendezvous(rendezvousHost,
                                   rendezvousTcpPort,
                                   rendezvousUdpPort,
                                   roomName,
                                   optionalPassword,
                                   playerName,
                                   region,
                                   gameVersion,
                                   modHash,
                                   listed,
                                   false,
                                   localUdpPort);
}

bool hostListedViaRendezvous(const std::string& rendezvousHost,
                             uint16_t rendezvousTcpPort,
                             uint16_t rendezvousUdpPort,
                             const std::string& roomName,
                             const std::string& optionalPassword,
                             const std::string& playerName,
                             const std::string& region,
                             const std::string& gameVersion,
                             const std::string& modHash,
                             bool listed,
                             bool isCampaign,
                             uint16_t localUdpPort)
{
    RendezvousClient::ServerKeys keys;
    if (!loadBuiltInKeysOrFail(keys))
        return false;

    const uint16_t hostGameUdpPort = normalizeHostLocalUdpPortForLanDiscovery(localUdpPort);

    rememberLastHostConfig(rendezvousHost, rendezvousTcpPort, rendezvousUdpPort,
                           roomName, optionalPassword, playerName, region, gameVersion,
                           modHash, isCampaign, listed, hostGameUdpPort, keys);

    setHostWaitingState();

    RendezvousClient::CreateRoomConfig cfg;
    fillCommon(cfg, rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys);
    cfg.roomName = roomName;
    cfg.playerName = playerName;
    cfg.region = region;
    cfg.password = optionalPassword;
    cfg.passwordRequired = !optionalPassword.empty();
    cfg.listed = listed;
    cfg.isCampaign = isCampaign;
    cfg.gameVersion = gameVersion;
    cfg.modHash = modHash;
    cfg.desiredPlayers = 2;
    cfg.localUdpPort = hostGameUdpPort;
    cfg.timeoutMs = 0; // Host may wait indefinitely for the second player.
    const std::function<bool()> cancelled = cfg.cancelRequested;
    cfg.onRoomCreated = [=, &keys](const std::string& roomId,
                                   const std::string& hostToken,
                                   uint64_t,
                                   uint32_t,
                                   uint16_t actualLocalUdpPort) {
        RendezvousClient::Result partial;
        partial.roomId = roomId;
        partial.hostToken = hostToken;
        rememberHostRoomForClose(rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys, partial);
        publishLanRoomForDiscovery(roomId, roomName, playerName, region, !optionalPassword.empty(),
                                   gameVersion, modHash, isCampaign, 2, actualLocalUdpPort, onlyTheHost, cancelled);
    };

    RendezvousClient::Result rv;
    std::string err;
    if (!RendezvousClient::createRoomAndWait(cfg, rv, &err))
    {
        DebugLog(("Rendezvous create failed: " + err + "\n").c_str());
        g_rendezvousFlowActive.store(false);
        // coop: a wait the host cancelled itself (it closed its own room) reports nothing, like the relist wait
        // above. The code that cancelled it has already put the session where it belongs, and this thread only
        // notices the cancel up to 300 ms later: a "connection lost" written here landed on whatever screen the
        // host had opened since, as "Server connection lost" over the host window or the next room's browser.
        if (err != "rendezvous cancelled")
        {
            forgetHostRoom();
            // no partner yet: -6 returns to the host window with the world kept (updateCoopTask)
            coopNoteConnectFailure(hostingFailureText(err, cfg.localUdpPort));
            onConnect = -6;
        }
        return false;
    }

    DebugLog(("Rendezvous created room " + rv.roomId + ", peer=" + rv.peerPlayerName + "\n").c_str());

    const bool udpOk = startUdpFromRendezvousResult(rv, playerName, cfg.cancelRequested);
    if (udpOk)
    {
        rememberHostRoomForClose(rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys, rv);
    }
    else
    {
        g_rendezvousFlowActive.store(false);
    }
    return udpOk;
}

void hostListedViaRendezvousAsync(const std::string& rendezvousHost,
                                  uint16_t rendezvousTcpPort,
                                  uint16_t rendezvousUdpPort,
                                  const std::string& roomName,
                                  const std::string& roomPassword,
                                  const std::string& playerName,
                                  const std::string& gameVersion,
                                  const std::string& modHash,
                                  bool listed,
                                  uint16_t localUdpPort,
                                  std::function<void(bool)> onComplete)
{
    hostListedViaRendezvousAsync(rendezvousHost,
                                 rendezvousTcpPort,
                                 rendezvousUdpPort,
                                 roomName,
                                 roomPassword,
                                 playerName,
                                 std::string(),
                                 gameVersion,
                                 modHash,
                                 listed,
                                 localUdpPort,
                                 std::move(onComplete));
}

void hostListedViaRendezvousAsync(const std::string& rendezvousHost,
                                  uint16_t rendezvousTcpPort,
                                  uint16_t rendezvousUdpPort,
                                  const std::string& roomName,
                                  const std::string& roomPassword,
                                  const std::string& playerName,
                                  const std::string& region,
                                  const std::string& gameVersion,
                                  const std::string& modHash,
                                  bool listed,
                                  uint16_t localUdpPort,
                                  std::function<void(bool)> onComplete)
{
    // Make the old UI state visible immediately when the Host button is
    // pressed. The worker thread will do the blocking rendezvous wait.
    setHostWaitingState();

    coopStartDetached([=]() {
        const bool ok = hostListedViaRendezvous(rendezvousHost,
                                                rendezvousTcpPort,
                                                rendezvousUdpPort,
                                                roomName,
                                                roomPassword,
                                                playerName,
                                                region,
                                                gameVersion,
                                                modHash,
                                                listed,
                                                localUdpPort);
        if (onComplete)
            onComplete(ok);
    });
}

bool joinListedViaRendezvous(const std::string& rendezvousHost,
                             uint16_t rendezvousTcpPort,
                             uint16_t rendezvousUdpPort,
                             const std::string& roomIdFromServerList,
                             const std::string& optionalPassword,
                             const std::string& playerName,
                             uint16_t localUdpPort)
{
    return joinListedViaRendezvous(rendezvousHost,
                                   rendezvousTcpPort,
                                   rendezvousUdpPort,
                                   roomIdFromServerList,
                                   optionalPassword,
                                   playerName,
                                   std::string(),
                                   std::string(),
                                   localUdpPort);
}

bool joinListedViaRendezvous(const std::string& rendezvousHost,
                             uint16_t rendezvousTcpPort,
                             uint16_t rendezvousUdpPort,
                             const std::string& roomIdFromServerList,
                             const std::string& optionalPassword,
                             const std::string& playerName,
                             const std::string& gameVersion,
                             const std::string& modHash,
                             uint16_t localUdpPort)
{
    RendezvousClient::ServerKeys keys;
    if (!loadBuiltInKeysOrFail(keys))
        return false;

    if (!startJoinFlow())
        return false;

    RendezvousClient::JoinRoomConfig cfg;
    fillCommon(cfg, rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys);
    cfg.roomId = roomIdFromServerList;
    cfg.playerName = playerName;
    cfg.password = optionalPassword;
    cfg.gameVersion = gameVersion;
    cfg.modHash = modHash;
    cfg.localUdpPort = localUdpPort;

    RendezvousClient::Result rv;
    std::string err;
    if (!RendezvousClient::joinRoomAndWait(cfg, rv, &err))
    {
        DebugLog(("Rendezvous join failed: " + err + "\n").c_str());
        if (err == "incompatible mods")
            rememberRefusedRoom(cfg, roomIdFromServerList);
        clearRendezvousFlowAfterFailedJoin(err);
        return false;
    }
    const bool udpOk = startUdpFromRendezvousResult(rv, playerName, cfg.cancelRequested);
    if (!udpOk)
        endJoinFlow();
    return udpOk;
}

bool joinLanRoomViaRendezvous(const std::string& rendezvousHost,
                              uint16_t rendezvousTcpPort,
                              uint16_t rendezvousUdpPort,
                              const std::string& roomIdFromServerList,
                              const std::string& lanHost,
                              uint16_t lanPort,
                              const std::string& optionalPassword,
                              const std::string& playerName,
                              uint16_t localUdpPort)
{
    return joinLanRoomViaRendezvous(rendezvousHost,
                                    rendezvousTcpPort,
                                    rendezvousUdpPort,
                                    roomIdFromServerList,
                                    lanHost,
                                    lanPort,
                                    optionalPassword,
                                    playerName,
                                    std::string(),
                                    std::string(),
                                    localUdpPort);
}

bool joinLanRoomViaRendezvous(const std::string& rendezvousHost,
							  uint16_t rendezvousTcpPort,
							  uint16_t rendezvousUdpPort,
							  const std::string& roomIdFromServerList,
							  const std::string& lanHost,
							  uint16_t lanPort,
							  const std::string& optionalPassword,
							  const std::string& playerName,
							  const std::string& gameVersion,
							  const std::string& modHash,
							  uint16_t localUdpPort)
{
	RendezvousClient::ServerKeys keys;
	if (!loadBuiltInKeysOrFail(keys))
		return false;

	if (!startJoinFlow())
		return false;

	RendezvousClient::JoinRoomConfig cfg;
	fillCommon(cfg, rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys);
	cfg.roomId = roomIdFromServerList;
	cfg.playerName = playerName;
	cfg.password = optionalPassword;
	cfg.gameVersion = gameVersion;
	cfg.modHash = modHash;
	cfg.localUdpPort = localUdpPort;

	RendezvousClient::Result rv;
	std::string err;
	if (!RendezvousClient::joinRoomAndWait(cfg, rv, &err))
	{
		DebugLog(("Rendezvous LAN join failed: " + err + "\n").c_str());
		if (err == "incompatible mods")
			rememberRefusedRoom(cfg, roomIdFromServerList);
		clearRendezvousFlowAfterFailedJoin(err);
		return false;
	}

	// A room service has already connected the players, over the local network where that works.
	if (rv.link)
	{
		const bool started = startUdpFromRendezvousResult(rv, playerName, cfg.cancelRequested);
		if (!started)
			endJoinFlow();
		return started;
	}

	// Use the LAN endpoint only when LAN discovery returned a valid address.
	// Otherwise keep the public endpoint returned by the rendezvous server.
	if (!lanHost.empty() && lanPort != 0)
	{
		rv.remoteHost = lanHost;
		rv.remotePort = lanPort;

		DebugLog(("Rendezvous LAN join using endpoint " +
				  rv.remoteHost + ":" +
				  std::to_string(rv.remotePort) + "\n")
					 .c_str());
	}
	else
	{
		DebugLog(("Rendezvous LAN join: invalid LAN endpoint; keeping rendezvous endpoint " +
				  rv.remoteHost + ":" +
				  std::to_string(rv.remotePort) + "\n")
					 .c_str());
	}

	// A valid endpoint is required even after the LAN fallback decision.
	if (rv.remoteHost.empty() || rv.remotePort == 0)
	{
		DebugLog("Rendezvous LAN join failed: no valid remote UDP endpoint\n");
		whileJoinRuns([]() {
			g_rendezvousFlowActive.store(false);
			coopNoteConnectFailure("The host's network address could not be found.");
			onConnect = -3;
		});
		return false;
	}

	const bool udpOk = startUdpFromRendezvousResult(rv, playerName, cfg.cancelRequested);
	if (!udpOk)
		endJoinFlow();

	return udpOk;
}

bool startViaRendezvous(const std::string& rendezvousHost,
                        uint16_t rendezvousTcpPort,
                        uint16_t rendezvousUdpPort,
                        const std::string& roomId,
                        const std::string& roomPassword,
                        const std::string& playerName,
                        uint16_t localUdpPort)
{
    RendezvousClient::ServerKeys keys;
    if (!loadBuiltInKeysOrFail(keys))
        return false;

    g_rendezvousFlowActive.store(true);

    RendezvousClient::Config cfg;
    fillCommon(cfg, rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys);
    cfg.roomId = roomId;
    cfg.roomPassword = roomPassword;
    cfg.playerName = playerName;
    cfg.localUdpPort = localUdpPort;
    cfg.desiredPlayers = 2;
    cfg.timeoutMs = 0; // Private/manual first peer may wait indefinitely.

    RendezvousClient::Result rv;
    std::string err;
    if (!RendezvousClient::perform(cfg, rv, &err))
    {
        DebugLog(("Rendezvous failed: " + err + "\n").c_str());
        clearRendezvousFlowAfterFailedJoin(err);
        return false;
    }
    const bool udpOk = startUdpFromRendezvousResult(rv, playerName, cfg.cancelRequested);
    if (!udpOk)
        g_rendezvousFlowActive.store(false);
    return udpOk;
}


bool closeListedRoomViaRendezvous()
{
    // Manual safety hook. Normally hostListedViaRendezvous(...) starts a
    // background monitor which calls this automatically after
    // connectionTCP::session.sessionLocked becomes true.
    if (!connectionTCP::session.sessionLocked)
        return false;

    return closeListedRoomNow();
}

bool refreshServerListViaRendezvous(const std::string& rendezvousHost,
                                    uint16_t rendezvousTcpPort,
                                    uint16_t rendezvousUdpPort,
                                    const std::string& gameVersion,
                                    const std::string& modHash,
                                    bool compatibleOnly,
                                    const std::string& serverBoxPublicKeyPath,
                                    const std::string& serverSignPublicKeyPath,
                                    std::vector<RendezvousClient::RoomInfo>& outRooms)
{
    outRooms.clear();

    RendezvousClient::ServerKeys keys;
    if (!loadPinnedServerKeys(serverBoxPublicKeyPath, serverSignPublicKeyPath, keys))
    {
        onConnect = -3;
        return false;
    }

    RendezvousClient::ListConfig cfg;
    fillCommon(cfg, rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys);
    cfg.gameVersion = gameVersion;
    cfg.modHash = modHash;
    cfg.compatibleOnly = compatibleOnly;

    rememberClientCompatibility(gameVersion, modHash);

    std::string err;
    if (!RendezvousClient::listRooms(cfg, outRooms, &err))
    {
        DebugLog(("Rendezvous list failed: " + err + "\n").c_str());
        return false;
    }
    return true;
}


bool hostListedViaRendezvous(const std::string& rendezvousHost,
                             uint16_t rendezvousTcpPort,
                             uint16_t rendezvousUdpPort,
                             const std::string& roomName,
                             const std::string& optionalPassword,
                             const std::string& playerName,
                             const std::string& gameVersion,
                             const std::string& modHash,
                             bool listed,
                             uint16_t localUdpPort,
                             const std::string& serverBoxPublicKeyPath,
                             const std::string& serverSignPublicKeyPath)
{
    return hostListedViaRendezvous(rendezvousHost,
                                   rendezvousTcpPort,
                                   rendezvousUdpPort,
                                   roomName,
                                   optionalPassword,
                                   playerName,
                                   std::string(),
                                   gameVersion,
                                   modHash,
                                   listed,
                                   localUdpPort,
                                   serverBoxPublicKeyPath,
                                   serverSignPublicKeyPath);
}

bool hostListedViaRendezvous(const std::string& rendezvousHost,
                             uint16_t rendezvousTcpPort,
                             uint16_t rendezvousUdpPort,
                             const std::string& roomName,
                             const std::string& optionalPassword,
                             const std::string& playerName,
                             const std::string& region,
                             const std::string& gameVersion,
                             const std::string& modHash,
                             bool listed,
                             uint16_t localUdpPort,
                             const std::string& serverBoxPublicKeyPath,
                             const std::string& serverSignPublicKeyPath)
{
    RendezvousClient::ServerKeys keys;
    if (!loadPinnedServerKeys(serverBoxPublicKeyPath, serverSignPublicKeyPath, keys))
    {
        onConnect = -3;
        return false;
    }

    const uint16_t hostGameUdpPort = normalizeHostLocalUdpPortForLanDiscovery(localUdpPort);

    rememberLastHostConfig(rendezvousHost, rendezvousTcpPort, rendezvousUdpPort,
                           roomName, optionalPassword, playerName, region, gameVersion,
                           modHash, false, listed, hostGameUdpPort, keys);

    setHostWaitingState();

    RendezvousClient::CreateRoomConfig cfg;
    fillCommon(cfg, rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys);
    cfg.roomName = roomName;
    cfg.playerName = playerName;
    cfg.region = region;
    cfg.password = optionalPassword;
    cfg.passwordRequired = !optionalPassword.empty();
    cfg.listed = listed;
    cfg.isCampaign = false;
    cfg.gameVersion = gameVersion;
    cfg.modHash = modHash;
    cfg.desiredPlayers = 2;
    cfg.localUdpPort = hostGameUdpPort;
    cfg.timeoutMs = 0; // Host may wait indefinitely for the second player.
    const std::function<bool()> cancelled = cfg.cancelRequested;
    cfg.onRoomCreated = [=, &keys](const std::string& roomId,
                                   const std::string& hostToken,
                                   uint64_t,
                                   uint32_t,
                                   uint16_t actualLocalUdpPort) {
        RendezvousClient::Result partial;
        partial.roomId = roomId;
        partial.hostToken = hostToken;
        rememberHostRoomForClose(rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys, partial);
        publishLanRoomForDiscovery(roomId, roomName, playerName, region, !optionalPassword.empty(),
                                   gameVersion, modHash, false, 2, actualLocalUdpPort, onlyTheHost, cancelled);
    };

    RendezvousClient::Result rv;
    std::string err;
    if (!RendezvousClient::createRoomAndWait(cfg, rv, &err))
    {
        DebugLog(("Rendezvous create failed: " + err + "\n").c_str());
        g_rendezvousFlowActive.store(false);
        // coop: a wait the host cancelled itself reports nothing (see the other hostListedViaRendezvous above)
        if (err != "rendezvous cancelled")
        {
            forgetHostRoom();
            // no partner yet: -6 returns to the host window with the world kept (updateCoopTask)
            coopNoteConnectFailure(hostingFailureText(err, cfg.localUdpPort));
            onConnect = -6;
        }
        return false;
    }

    DebugLog(("Rendezvous created room " + rv.roomId + ", peer=" + rv.peerPlayerName + "\n").c_str());

    const bool udpOk = startUdpFromRendezvousResult(rv, playerName, cfg.cancelRequested);
    if (udpOk)
    {
        rememberHostRoomForClose(rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys, rv);
    }
    else
    {
        g_rendezvousFlowActive.store(false);
    }
    return udpOk;
}

bool joinListedViaRendezvous(const std::string& rendezvousHost,
                             uint16_t rendezvousTcpPort,
                             uint16_t rendezvousUdpPort,
                             const std::string& roomIdFromServerList,
                             const std::string& optionalPassword,
                             const std::string& playerName,
                             uint16_t localUdpPort,
                             const std::string& serverBoxPublicKeyPath,
                             const std::string& serverSignPublicKeyPath)
{
    RendezvousClient::ServerKeys keys;
    if (!loadPinnedServerKeys(serverBoxPublicKeyPath, serverSignPublicKeyPath, keys))
    {
        onConnect = -3;
        return false;
    }

    if (!startJoinFlow())
        return false;

    RendezvousClient::JoinRoomConfig cfg;
    fillCommon(cfg, rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys);
    cfg.roomId = roomIdFromServerList;
    cfg.playerName = playerName;
    cfg.password = optionalPassword;
    cfg.localUdpPort = localUdpPort;

    RendezvousClient::Result rv;
    std::string err;
    if (!RendezvousClient::joinRoomAndWait(cfg, rv, &err))
    {
        DebugLog(("Rendezvous join failed: " + err + "\n").c_str());
        if (err == "incompatible mods")
            rememberRefusedRoom(cfg, roomIdFromServerList);
        clearRendezvousFlowAfterFailedJoin(err);
        return false;
    }
    const bool udpOk = startUdpFromRendezvousResult(rv, playerName, cfg.cancelRequested);
    if (!udpOk)
        endJoinFlow();
    return udpOk;
}

// Manual invite-code API. If room does not exist, server creates it; otherwise
// server joins it. Useful for private-room testing.
bool startViaRendezvous(const std::string& rendezvousHost,
                        uint16_t rendezvousTcpPort,
                        uint16_t rendezvousUdpPort,
                        const std::string& roomId,
                        const std::string& roomPassword,
                        const std::string& playerName,
                        uint16_t localUdpPort,
                        const std::string& serverBoxPublicKeyPath,
                        const std::string& serverSignPublicKeyPath)
{
    RendezvousClient::ServerKeys keys;
    if (!loadPinnedServerKeys(serverBoxPublicKeyPath, serverSignPublicKeyPath, keys))
    {
        onConnect = -3;
        return false;
    }

    g_rendezvousFlowActive.store(true);

    RendezvousClient::Config cfg;
    fillCommon(cfg, rendezvousHost, rendezvousTcpPort, rendezvousUdpPort, keys);
    cfg.roomId = roomId;
    cfg.roomPassword = roomPassword;
    cfg.playerName = playerName;
    cfg.localUdpPort = localUdpPort;
    cfg.desiredPlayers = 2;
    cfg.timeoutMs = 0; // Private/manual first peer may wait indefinitely.

    RendezvousClient::Result rv;
    std::string err;
    if (!RendezvousClient::perform(cfg, rv, &err))
    {
        DebugLog(("Rendezvous failed: " + err + "\n").c_str());
        clearRendezvousFlowAfterFailedJoin(err);
        return false;
    }
    const bool udpOk = startUdpFromRendezvousResult(rv, playerName, cfg.cancelRequested);
    if (!udpOk)
        g_rendezvousFlowActive.store(false);
    return udpOk;
}

// Compatibility wrappers for names used in the previous drafts.
bool refreshCoopServerListViaRendezvous(const std::string& rendezvousHost,
                                        uint16_t rendezvousTcpPort,
                                        uint16_t rendezvousUdpPort,
                                        const std::string& gameVersion,
                                        const std::string& modHash,
                                        bool compatibleOnly,
                                        const std::string& serverBoxPublicKeyPath,
                                        const std::string& serverSignPublicKeyPath,
                                        std::vector<RendezvousClient::RoomInfo>& outRooms)
{
    return refreshServerListViaRendezvous(rendezvousHost, rendezvousTcpPort, rendezvousUdpPort,
                                          gameVersion, modHash, compatibleOnly,
                                          serverBoxPublicKeyPath, serverSignPublicKeyPath,
                                          outRooms);
}

bool hostListedCoopViaRendezvous(const std::string& rendezvousHost,
                                 uint16_t rendezvousTcpPort,
                                 uint16_t rendezvousUdpPort,
                                 const std::string& roomName,
                                 const std::string& optionalPassword,
                                 const std::string& playerName,
                                 const std::string& gameVersion,
                                 const std::string& modHash,
                                 bool listed,
                                 uint16_t localUdpPort,
                                 const std::string& serverBoxPublicKeyPath,
                                 const std::string& serverSignPublicKeyPath)
{
    return hostListedViaRendezvous(rendezvousHost, rendezvousTcpPort, rendezvousUdpPort,
                                   roomName, optionalPassword, playerName, std::string(), gameVersion,
                                   modHash, listed, localUdpPort,
                                   serverBoxPublicKeyPath, serverSignPublicKeyPath);
}

bool joinListedCoopViaRendezvous(const std::string& rendezvousHost,
                                 uint16_t rendezvousTcpPort,
                                 uint16_t rendezvousUdpPort,
                                 const std::string& roomIdFromServerList,
                                 const std::string& optionalPassword,
                                 const std::string& playerName,
                                 uint16_t localUdpPort,
                                 const std::string& serverBoxPublicKeyPath,
                                 const std::string& serverSignPublicKeyPath)
{
    return joinListedViaRendezvous(rendezvousHost, rendezvousTcpPort, rendezvousUdpPort,
                                   roomIdFromServerList, optionalPassword, playerName,
                                   localUdpPort, serverBoxPublicKeyPath, serverSignPublicKeyPath);
}

bool startCoopViaRendezvous(const std::string& rendezvousHost,
                            uint16_t rendezvousTcpPort,
                            uint16_t rendezvousUdpPort,
                            const std::string& roomId,
                            const std::string& roomPassword,
                            const std::string& playerName,
                            uint16_t localUdpPort,
                            const std::string& serverBoxPublicKeyPath,
                            const std::string& serverSignPublicKeyPath)
{
    return startViaRendezvous(rendezvousHost, rendezvousTcpPort, rendezvousUdpPort,
                              roomId, roomPassword, playerName, localUdpPort,
                              serverBoxPublicKeyPath, serverSignPublicKeyPath);
}

} 
