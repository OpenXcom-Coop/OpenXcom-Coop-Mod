#include "rendezvous_config.h"
#include "room_service_client.h"

#include "../../Engine/CrossPlatform.h"
#include "../../Engine/Options.h"
#include "../../version.h"

#include <sodium.h>
#include <json/json.h>

#include <atomic>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <mutex>

namespace OpenXcom
{

namespace
{
    struct RendezvousServerEntry
    {
        std::string name;
        std::string host;
        uint16_t tcpPort = 0;
        uint16_t udpPort = 0;
        std::string serverBoxPublicKeyB64;
        std::string serverSignPublicKeyB64;
        std::string stun, serviceKey; // room service only
    };

    std::once_flag g_loadOnce;
    std::vector<RendezvousServerEntry> g_servers;
    std::string g_loadedPath;
    std::atomic<size_t> g_activeServer(0);

    std::string joinPath(const std::string& folder, const std::string& file)
    {
        if (folder.empty())
            return file;
        const char last = folder.back();
        if (last == '/' || last == '\\')
            return folder + file;
        return folder + "/" + file;
    }

    // Returns the ordered list of candidate config paths.
    std::vector<std::string> candidatePaths()
    {
        std::vector<std::string> paths;

        if (const char* env = std::getenv("OXC_RENDEZVOUS_CONFIG"))
        {
            if (env[0] != '\0')
                paths.push_back(env);
        }

        // Portable: next to the executable. Easiest for testing/deployment.
        paths.push_back(joinPath(CrossPlatform::getExeFolder(), "rendezvous.json"));

        // Alongside the game's other settings.
        paths.push_back(joinPath(Options::getConfigFolder(), "rendezvous.json"));

        return paths;
    }

    void parseInto(std::istream& in, std::vector<RendezvousServerEntry>& out)
    {
        Json::Value root;
        Json::CharReaderBuilder builder;
        std::string errs;
        if (!Json::parseFromStream(builder, in, &root, &errs))
            return; // malformed file -> no servers (callers report "not configured")

        const Json::Value& servers = root["servers"];
        if (!servers.isArray())
            return;

        for (Json::ArrayIndex i = 0; i < servers.size(); ++i)
        {
            const Json::Value& s = servers[i];

            RendezvousServerEntry e;
            e.name = s.get("name", "").asString();
            const std::string kind = s.get("kind", "").asString();
            if (kind == "rooms")
            {
                e.host = s.get("url", "").asString();
                e.stun = s.get("stun", "").asString();
                e.serviceKey = s.get("key", "").asString();
                if (!RoomService::isAddress(e.host))
                    continue;
            }
            else if (!kind.empty())
                continue; // made for a newer game
            else
                e.host = s.get("host", "").asString();
            e.tcpPort = static_cast<uint16_t>(s.get("tcpPort", 0).asUInt());
            e.udpPort = static_cast<uint16_t>(s.get("udpPort", 0).asUInt());
            e.serverBoxPublicKeyB64 = s.get("serverBoxPublicKey", "").asString();
            e.serverSignPublicKeyB64 = s.get("serverSignPublicKey", "").asString();

            if (e.name.empty())
                e.name = "Server " + std::to_string(i + 1);

            out.push_back(std::move(e));
        }
    }

    void loadImpl()
    {
        const std::vector<std::string> paths = candidatePaths();
        if (!paths.empty())
            g_loadedPath = paths.front();

        for (const std::string& path : paths)
        {
            std::ifstream f = CrossPlatform::openInput(path);
            if (!f) // a path from the environment is in the system's own encoding, not UTF-8
                f.open(path.c_str(), std::ios::binary);
            if (!f)
                continue;

            parseInto(f, g_servers);
            g_loadedPath = path;
            return;
        }
        // No file found: g_servers stays empty and callers report "not configured".
    }

    const std::vector<RendezvousServerEntry>& servers()
    {
        std::call_once(g_loadOnce, loadImpl);
        return g_servers;
    }

    bool decodeBase64Key(const char* fieldName,
                         const std::string& base64,
                         unsigned char* out,
                         size_t outSize,
                         std::string* error)
    {
        if (base64.empty())
        {
            if (error)
                *error = std::string("Rendezvous key not configured: ") + fieldName;
            return false;
        }

        size_t decodedLen = 0;
        if (sodium_base642bin(out,
                              outSize,
                              base64.c_str(),
                              base64.size(),
                              nullptr,
                              &decodedLen,
                              nullptr,
                              sodium_base64_VARIANT_ORIGINAL) != 0 ||
            decodedLen != outSize)
        {
            if (error)
                *error = std::string("Invalid rendezvous key: ") + fieldName;
            return false;
        }

        return true;
    }

    bool decodeKeysFor(const RendezvousServerEntry& e,
                       RendezvousClient::ServerKeys& outKeys,
                       std::string* error)
    {
        if (RoomService::isAddress(e.host))
            return true; // needs none

        if (sodium_init() < 0)
        {
            if (error)
                *error = "libsodium init failed";
            return false;
        }

        if (!decodeBase64Key("server_box_public_key",
                             e.serverBoxPublicKeyB64,
                             outKeys.serverBoxPublicKey.data(),
                             outKeys.serverBoxPublicKey.size(),
                             error))
        {
            return false;
        }

        if (!decodeBase64Key("server_sign_public_key",
                             e.serverSignPublicKeyB64,
                             outKeys.serverSignPublicKey.data(),
                             outKeys.serverSignPublicKey.size(),
                             error))
        {
            return false;
        }

        return true;
    }

    // Active index clamped to a valid range for the current server list.
    size_t activeIndex()
    {
        const size_t count = servers().size();
        if (count == 0)
            return 0;
        size_t idx = g_activeServer.load();
        if (idx >= count)
            idx = 0;
        return idx;
    }
}

std::vector<std::string> getRendezvousServerNames()
{
    std::vector<std::string> names;
    for (const auto& e : servers())
        names.push_back(e.name);
    return names;
}

size_t getRendezvousServerCount()
{
    return servers().size();
}

size_t getActiveRendezvousServer()
{
    return activeIndex();
}

std::string getActiveRendezvousServerName()
{
    const auto& list = servers();
    if (list.empty())
        return std::string();
    return list[activeIndex()].name;
}

void setActiveRendezvousServer(size_t index)
{
    const size_t count = servers().size();
    if (count == 0)
        return;
    if (index >= count)
        index = 0;
    g_activeServer.store(index);
}

void setActiveRendezvousServerByName(const std::string& name)
{
    const auto& list = servers();
    for (size_t i = 0; i < list.size(); ++i)
    {
        if (list[i].name == name)
        {
            g_activeServer.store(i);
            return;
        }
    }
    // Unknown/empty name: fall back to the first configured server.
    g_activeServer.store(0);
}

bool getRendezvousServerConfig(size_t index,
                               BuiltInRendezvousConfig& outCfg,
                               RendezvousClient::ServerKeys& outKeys,
                               std::string* error)
{
    const auto& list = servers();
    if (index >= list.size())
    {
        if (error)
            *error = "Rendezvous server index out of range";
        return false;
    }

    const RendezvousServerEntry& e = list[index];
    outCfg.host = e.host;
    outCfg.tcpPort = e.tcpPort;
    outCfg.udpPort = e.udpPort;
    outCfg.gameVersion = getReportedGameVersion();

    return decodeKeysFor(e, outKeys, error);
}

BuiltInRendezvousConfig getBuiltInRendezvousConfig()
{
    BuiltInRendezvousConfig cfg;
    const auto& list = servers();
    if (list.empty())
        return cfg;

    const RendezvousServerEntry& e = list[activeIndex()];
    cfg.host = e.host;
    cfg.tcpPort = e.tcpPort;
    cfg.udpPort = e.udpPort;
    cfg.gameVersion = getReportedGameVersion();
    return cfg;
}

void addRoomServiceSettings(RendezvousClient::CommonConfig& cfg)
{
    for (const auto& e : servers())
    {
        if (e.host == cfg.serverHost)
        {
            cfg.stunServer = e.stun;
            cfg.serviceKey = e.serviceKey;
            return;
        }
    }
}

bool loadBuiltInRendezvousKeys(RendezvousClient::ServerKeys& outKeys, std::string* error)
{
    const auto& list = servers();
    if (list.empty())
    {
        if (error)
            *error = "No rendezvous servers configured";
        return false;
    }

    return decodeKeysFor(list[activeIndex()], outKeys, error);
}

std::string getRendezvousConfigPath()
{
    servers();
    return g_loadedPath;
}

namespace
{
    // Read by join worker threads, so every access holds the lock.
    std::mutex g_reportedMutex;
    bool g_reportedVersionReplaced = false;
    std::string g_reportedVersion;
    bool g_reportedModsReplaced = false;
    std::vector<std::pair<std::string, std::string>> g_reportedMods;
}

std::string getReportedGameVersion()
{
    std::lock_guard<std::mutex> lock(g_reportedMutex);
    return g_reportedVersionReplaced ? g_reportedVersion : std::string(OPENXCOM_VERSION_LONG);
}

std::vector<std::pair<std::string, std::string>> getReportedMods(const std::vector<std::string>& loadedIds)
{
    {
        std::lock_guard<std::mutex> lock(g_reportedMutex);
        if (g_reportedModsReplaced)
            return g_reportedMods;
    }

    std::vector<std::pair<std::string, std::string>> mods;
    const auto& infos = Options::getModInfos();
    for (const auto& id : loadedIds)
    {
        auto it = infos.find(id);
        mods.push_back(std::make_pair(id, it != infos.end() ? it->second.getVersion() : std::string()));
    }
    return mods;
}

std::string coopModListString(const std::vector<std::pair<std::string, std::string>>& mods)
{
    std::string list;
    for (const auto& mod : mods)
        list += mod.first + ":" + mod.second + ";";
    return list;
}

std::string getReportedModList(const std::vector<std::string>& loadedIds)
{
    return coopModListString(getReportedMods(loadedIds));
}

std::vector<std::pair<std::string, std::string>> parseCoopModList(const std::string& list)
{
    std::vector<std::pair<std::string, std::string>> mods;
    size_t start = 0;
    while (start < list.size())
    {
        size_t end = list.find(';', start);
        if (end == std::string::npos)
            end = list.size();
        const std::string entry = list.substr(start, end - start);
        if (!entry.empty())
        {
            const size_t colon = entry.find(':');
            if (colon == std::string::npos)
                mods.push_back(std::make_pair(entry, std::string()));
            else
                mods.push_back(std::make_pair(entry.substr(0, colon), entry.substr(colon + 1)));
        }
        start = end + 1;
    }
    return mods;
}

bool isCoopJoinCompatible(const std::string& hostVersion, const std::string& hostMods,
                          const std::string& localVersion, const std::string& localMods)
{
    return !hostVersion.empty() && hostVersion == localVersion
        && !hostMods.empty() && hostMods == localMods;
}

void setReportedGameVersionForTest(const std::string& version)
{
    std::lock_guard<std::mutex> lock(g_reportedMutex);
    g_reportedVersionReplaced = true;
    g_reportedVersion = version;
}

void setReportedModsForTest(const std::vector<std::pair<std::string, std::string>>& mods)
{
    std::lock_guard<std::mutex> lock(g_reportedMutex);
    g_reportedModsReplaced = true;
    g_reportedMods = mods;
}

void clearReportedIdentityForTest()
{
    std::lock_guard<std::mutex> lock(g_reportedMutex);
    g_reportedVersionReplaced = false;
    g_reportedVersion.clear();
    g_reportedModsReplaced = false;
    g_reportedMods.clear();
}

}
