#include "connection_lan_discovery.h"
#include "../connectionTCP.h"
#include "../CoopJson.h"

#include <SDL_net.h>
#include <json/json.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>
#include <thread>

namespace OpenXcom
{
namespace
{
    static const uint32_t kLanProtocolVersion = 2;
    static const char* kDiscoverType = "OPENXCOM_LAN_DISCOVER";
    static const char* kRoomType = "OPENXCOM_LAN_ROOM";

    // An answer holds the host's whole list of mods. Earlier versions take no more than the short one, so a search says
    // how much it takes. The long one is a little less than macOS sends in one datagram.
    static const size_t kShortAnswer = 1000;
    static const size_t kLongAnswer = 9000;

    std::mutex g_lanMutex;
    RendezvousClient::RoomInfo g_lanRoom;
    std::function<uint32_t()> g_lanPlayers;
    bool g_lanRoomValid = false;
    std::atomic<bool> g_lanStop(false);
    std::thread g_lanThread;
    std::mutex g_lanThreadMutex; // g_lanThread is started and ended by the game's thread and by the one that has the room

    std::string compactJson(const Json::Value& v)
    {
        Json::StreamWriterBuilder wb;
        wb["indentation"] = "";
        return Json::writeString(wb, v);
    }

    // Everybody on the network can send to these ports. False = the datagram is no message of this kind.
    bool readLanMessage(const UDPpacket* pkt, const char* type, Json::Value& msg)
    {
        const std::string text(reinterpret_cast<const char*>(pkt->data), static_cast<size_t>(pkt->len));
        if (!coopReadObject(text, msg) || msg["type"] != type)
            return false;
        // No field is a list or an object, and those that are read as a number are one.
        for (const Json::Value& field : msg)
            if (!field.isConvertibleTo(Json::stringValue))
                return false;
        for (const char* number : {"version", "udp_port", "players", "max_players", "answer_size"})
            if (msg.isMember(number) && !msg[number].isUInt())
                return false;
        for (const char* flag : {"password_required", "is_campaign"})
            if (msg.isMember(flag) && !msg[flag].isBool())
                return false;
        return msg["version"].asUInt() == kLanProtocolVersion;
    }

    // False = the message is too long for the packet.
    bool putLanMessage(UDPpacket* pkt, const std::string& payload)
    {
        if (payload.size() > static_cast<size_t>(pkt->maxlen))
            return false;
        pkt->len = static_cast<int>(payload.size());
        std::memcpy(pkt->data, payload.data(), payload.size());
        return true;
    }

    std::string discoverRequest(const std::string& gameVersion, const std::string& modHash)
    {
        Json::Value req;
        req["type"] = kDiscoverType;
        req["version"] = kLanProtocolVersion;
        req["game_version"] = gameVersion;
        req["mod_hash"] = modHash;
        req["answer_size"] = Json::UInt(kLongAnswer);
        return compactJson(req);
    }

    std::string ipToString(const IPaddress& a)
    {
        const Uint32 host = SDL_SwapBE32(a.host);
        char buf[64];
        std::snprintf(buf, sizeof(buf), "%u.%u.%u.%u",
                      static_cast<unsigned>((host >> 24) & 0xff),
                      static_cast<unsigned>((host >> 16) & 0xff),
                      static_cast<unsigned>((host >> 8) & 0xff),
                      static_cast<unsigned>(host & 0xff));
        return std::string(buf);
    }

    void mergeRoom(std::vector<RendezvousClient::RoomInfo>& ioRooms,
                   const RendezvousClient::RoomInfo& lanRoom)
    {
        for (auto& existing : ioRooms)
        {
            if (!existing.roomId.empty() && existing.roomId == lanRoom.roomId)
            {
                // Same room exists from the internet server list. Prefer LAN
                // endpoint locally, so joining this row avoids NAT hairpin.
                existing.isLan = true;
                existing.lanHost = lanRoom.lanHost;
                existing.lanPort = lanRoom.lanPort;
                if (!lanRoom.region.empty()) existing.region = lanRoom.region;
                existing.isCampaign = lanRoom.isCampaign;
                return;
            }
        }
        ioRooms.push_back(lanRoom);
    }


    bool roomFromLanResponse(const Json::Value& msg,
                             const IPaddress& sourceAddress,
                             const std::string& gameVersion,
                             const std::string& modHash,
                             bool compatibleOnly,
                             RendezvousClient::RoomInfo& room)
    {
        room = RendezvousClient::RoomInfo();
        room.isLan = true;
        room.roomId = msg.get("room_id", "").asString();
        room.name = msg.get("room_name", "LAN Game").asString();
        room.hostName = msg.get("host_name", "Host").asString();
        room.region = msg.get("region", "LAN").asString();
        room.players = msg.get("players", 1).asUInt();
        room.maxPlayers = msg.get("max_players", 2).asUInt();
        room.passwordRequired = msg.get("password_required", false).asBool();
        room.isCampaign = msg.get("is_campaign", false).asBool();
        room.gameVersion = msg.get("game_version", "").asString();
        room.modHash = msg.get("mod_hash", "").asString();
        room.lanHost = ipToString(sourceAddress);
        room.lanPort = static_cast<uint16_t>(msg.get("udp_port", 0).asUInt());

        if (room.roomId.empty() || room.lanHost.empty() || room.lanPort == 0)
            return false;

        if (compatibleOnly)
        {
            // a room on another build, or one that reports no build, is left out
            if (room.gameVersion.empty() || room.gameVersion != gameVersion)
                return false;
            if (!modHash.empty() && !room.modHash.empty() && room.modHash != modHash)
                return false;
        }

        return true;
    }

    void lanResponderThread()
    {
        if (SDLNet_Init() == -1)
        {
            DebugLog("LAN discovery: SDLNet_Init failed; LAN list will be disabled\n");
            return;
        }

        UDPsocket sock = SDLNet_UDP_Open(lanDiscoveryPort());
        if (!sock)
        {
            DebugLog(("LAN discovery: could not open UDP port " + std::to_string(lanDiscoveryPort()) +
                      "; LAN list will be disabled\n").c_str());
            return;
        }

        UDPpacket* pkt = SDLNet_AllocPacket(static_cast<int>(kLongAnswer));
        if (!pkt)
        {
            SDLNet_UDP_Close(sock);
            DebugLog("LAN discovery: could not allocate UDP packet\n");
            return;
        }

        DebugLog(("LAN discovery: responder listening on UDP " +
                  std::to_string(lanDiscoveryPort()) + "\n").c_str());

        while (!g_lanStop.load())
        {
            while (SDLNet_UDP_Recv(sock, pkt) > 0)
            {
                Json::Value req;
                if (!readLanMessage(pkt, kDiscoverType, req))
                    continue;

                RendezvousClient::RoomInfo room;
                {
                    std::lock_guard<std::mutex> lock(g_lanMutex);
                    if (!g_lanRoomValid)
                        continue;
                    room = g_lanRoom;
                    room.players = g_lanPlayers();
                }

                const std::string requestedVersion = req.get("game_version", "").asString();
                const std::string requestedModHash = req.get("mod_hash", "").asString();
                if (!requestedVersion.empty() && !room.gameVersion.empty() && requestedVersion != room.gameVersion)
                    continue;
                if (!requestedModHash.empty() && !room.modHash.empty() && requestedModHash != room.modHash)
                    continue;

                Json::Value out;
                out["type"] = kRoomType;
                out["version"] = kLanProtocolVersion;
                out["room_id"] = room.roomId;
                out["room_name"] = room.name;
                out["host_name"] = room.hostName;
                out["region"] = room.region.empty() ? "LAN" : room.region;
                out["players"] = Json::UInt(room.players);
                out["max_players"] = Json::UInt(room.maxPlayers);
                out["password_required"] = room.passwordRequired;
                out["is_campaign"] = room.isCampaign;
                out["game_version"] = room.gameVersion;
                out["mod_hash"] = room.modHash;
                out["udp_port"] = Json::UInt(room.lanPort);

                const std::string payload = compactJson(out);
                const size_t taken = std::max<size_t>(kShortAnswer, req.get("answer_size", 0).asUInt());
                if (payload.size() > taken || !putLanMessage(pkt, payload))
                {
                    DebugLog(("LAN discovery: the answer is too long for the one who asks (" +
                              std::to_string(payload.size()) + " bytes)\n").c_str());
                    continue;
                }
                // Send the response directly to the requester. The requester
                // reads the source IP from the packet and uses that as lanHost.
                SDLNet_UDP_Send(sock, -1, pkt);
            }
            SDL_Delay(10);
        }

        SDLNet_FreePacket(pkt);
        SDLNet_UDP_Close(sock);
        DebugLog("LAN discovery: responder stopped\n");
    }
}

uint16_t lanDiscoveryPort()
{
    static const uint16_t port = []() -> uint16_t
    {
        const char* own = std::getenv("OXC_TEST_PORT") ? std::getenv("OXC_LAN_PORT") : nullptr;
        const int number = own ? std::atoi(own) : 0;
        return number > 0 && number < 65535 ? static_cast<uint16_t>(number) : static_cast<uint16_t>(39002);
    }();
    return port;
}

void startLanDiscoveryHost(const RendezvousClient::RoomInfo& room, const std::function<uint32_t()>& players,
                           const std::function<bool()>& cancelled)
{
    // Whoever cancels stops the thread after that, under this lock: a room that opens late cannot start it again.
    std::lock_guard<std::mutex> threadLock(g_lanThreadMutex);
    if (cancelled())
        return;

    {
        std::lock_guard<std::mutex> lock(g_lanMutex);
        g_lanRoom = room;
        g_lanPlayers = players;
        g_lanRoom.isLan = true;
        if (g_lanRoom.region.empty())
            g_lanRoom.region = "LAN";
        g_lanRoomValid = !g_lanRoom.roomId.empty() && g_lanRoom.lanPort != 0;
    }

    if (!g_lanRoomValid)
    {
        DebugLog("LAN discovery: not started because roomId or lanPort is missing\n");
        return;
    }

    if (g_lanThread.joinable())
        return;

    g_lanStop.store(false);
    g_lanThread = std::thread(lanResponderThread);
}

void stopLanDiscoveryHost()
{
    {
        std::lock_guard<std::mutex> lock(g_lanMutex);
        g_lanRoomValid = false;
    }

    std::lock_guard<std::mutex> lock(g_lanThreadMutex);
    g_lanStop.store(true);
    if (g_lanThread.joinable())
        g_lanThread.join();
}

void refreshLanServerList(std::vector<RendezvousClient::RoomInfo>& ioRooms,
                          const std::string& gameVersion,
                          const std::string& modHash,
                          bool compatibleOnly,
                          uint32_t timeoutMs)
{
    if (SDLNet_Init() == -1)
        return;

    UDPsocket sock = SDLNet_UDP_Open(0);
    if (!sock)
        return;

    UDPpacket* pkt = SDLNet_AllocPacket(static_cast<int>(kLongAnswer));
    if (!pkt)
    {
        SDLNet_UDP_Close(sock);
        return;
    }

    IPaddress broadcast{};
    if (SDLNet_ResolveHost(&broadcast, "255.255.255.255", lanDiscoveryPort()) == -1)
    {
        SDLNet_FreePacket(pkt);
        SDLNet_UDP_Close(sock);
        return;
    }

    pkt->address = broadcast;
    if (putLanMessage(pkt, discoverRequest(gameVersion, modHash)))
        SDLNet_UDP_Send(sock, -1, pkt);

    const uint64_t start = static_cast<uint64_t>(SDL_GetTicks());
    while (static_cast<uint64_t>(SDL_GetTicks()) - start < timeoutMs)
    {
        while (SDLNet_UDP_Recv(sock, pkt) > 0)
        {
            Json::Value msg;
            if (!readLanMessage(pkt, kRoomType, msg))
                continue;

            RendezvousClient::RoomInfo room;
            if (!roomFromLanResponse(msg, pkt->address, gameVersion, modHash, compatibleOnly, room))
                continue;

            mergeRoom(ioRooms, room);
        }
        SDL_Delay(10);
    }

    SDLNet_FreePacket(pkt);
    SDLNet_UDP_Close(sock);
}

bool findLanRoomByAddress(const std::string& hostLanIp,
                          RendezvousClient::RoomInfo& outRoom,
                          const std::string& gameVersion,
                          const std::string& modHash,
                          bool compatibleOnly,
                          uint32_t timeoutMs)
{
    outRoom = RendezvousClient::RoomInfo();

    if (hostLanIp.empty())
        return false;

    if (SDLNet_Init() == -1)
        return false;

    UDPsocket sock = SDLNet_UDP_Open(0);
    if (!sock)
        return false;

    UDPpacket* pkt = SDLNet_AllocPacket(static_cast<int>(kLongAnswer));
    if (!pkt)
    {
        SDLNet_UDP_Close(sock);
        return false;
    }

    IPaddress target{};
    if (SDLNet_ResolveHost(&target, hostLanIp.c_str(), lanDiscoveryPort()) == -1)
    {
        SDLNet_FreePacket(pkt);
        SDLNet_UDP_Close(sock);
        return false;
    }

    const std::string payload = discoverRequest(gameVersion, modHash);
    const uint64_t start = static_cast<uint64_t>(SDL_GetTicks());
    uint64_t lastSend = 0;

    while (static_cast<uint64_t>(SDL_GetTicks()) - start < timeoutMs)
    {
        const uint64_t now = static_cast<uint64_t>(SDL_GetTicks());
        if (lastSend == 0 || now - lastSend >= 100)
        {
            // every time, because the packet holds what came in since
            pkt->address = target;
            if (putLanMessage(pkt, payload))
                SDLNet_UDP_Send(sock, -1, pkt);
            lastSend = now;
        }

        while (SDLNet_UDP_Recv(sock, pkt) > 0)
        {
            Json::Value msg;
            if (!readLanMessage(pkt, kRoomType, msg))
                continue;

            RendezvousClient::RoomInfo room;
            if (!roomFromLanResponse(msg, pkt->address, gameVersion, modHash, compatibleOnly, room))
                continue;

            outRoom = room;
            SDLNet_FreePacket(pkt);
            SDLNet_UDP_Close(sock);
            return true;
        }

        SDL_Delay(10);
    }

    SDLNet_FreePacket(pkt);
    SDLNet_UDP_Close(sock);
    return false;
}

}
