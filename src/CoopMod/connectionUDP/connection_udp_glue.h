#pragma once

#include "connectionUDP.h"

#include <array>
#include <cstdint>
#include <functional>
#include <string>

namespace OpenXcom
{

bool isConnectionUDPActive();

// True while startUdpPeer() runs, on a thread of its own when a room service found the player. The transport may have the
// player's first messages before the session's state is set. The game leaves them in the queue until then: it would take
// them for a TCP player's.
bool isUdpPeerStarting();

// Optional compatibility function. Normal gameplay code can keep using
// sendTCPPacketStaticData(...), which sends over UDP as well.
void sendUDPPacketStaticData(std::string data);

// HOST: from now on this game takes players over UDP, until stopUdpPeer(). Nobody is here yet. The loss of the last player does not end it, nor
// whatever brings the players. Does nothing and returns false once `cancelled` says that this game has left.
bool openUdpHost(const std::function<bool()>& cancelled = nullptr);
bool udpHostStays();

// Starts the connection to one player, on any thread. On a host that has openUdpHost() behind it, or that has other players, this adds one more
// and changes nothing for the others. The player's greeting comes over it, and the game decides then who gets a place. When that player is
// gone, or was refused, the connection ends and lets go of the link.
// With a link the players are connected already, and the addresses and ports are not used.
// Does nothing and returns false once `cancelled` says that this player has left.
bool startUdpPeer(const std::string& remoteHost,
                  uint16_t remotePort,
                  uint16_t localPort,
                  uint64_t sessionId,
                  const std::array<unsigned char, connectionUDP::kSessionKeyBytes>& sessionKey,
                  bool isHost,
                  const std::string& playerName = std::string(),
                  bool sendInitServerWhenClient = true,
                  const std::shared_ptr<PacketLink>& link = nullptr,
                  const std::function<bool()>& cancelled = nullptr);

// The same for one more player who arrives over a link, once for each of them.
bool addUdpPeer(const std::shared_ptr<PacketLink>& link,
                uint64_t sessionId,
                const std::array<unsigned char, connectionUDP::kSessionKeyBytes>& sessionKey,
                const std::function<bool()>& cancelled = nullptr);

using DirectLanBoolCallback = std::function<void(bool ok)>;

// Direct LAN host helper: one UDP port that takes every player who knows the password, for tests.
// The normal host path is hostListedViaRendezvousAsync(...), which creates one
// shared Internet/LAN-discovery room.
// password may be empty; it deterministically derives the UDP sessionId/sessionKey.
bool startDirectLanHost(uint16_t localUdpPort,
                        const std::string& playerName,
                        const std::string& password);

// Direct-LAN JOIN (client) entry point; see the .cpp.
bool startDirectLanJoin(const std::string& remoteHost,
                        uint16_t remotePort,
                        uint16_t localUdpPort,
                        const std::string& playerName,
                        const std::string& password);

void lockUdpSessionWhenBothReady();
void stopUdpPeer();

// Backwards-compatible names from earlier drafts.
bool startCoopUdpPeer(const std::string& remoteHost,
                      uint16_t remotePort,
                      uint16_t localPort,
                      uint64_t sessionId,
                      const std::array<unsigned char, connectionUDP::kSessionKeyBytes>& sessionKey,
                      bool isHost,
                      const std::string& playerName = std::string(),
                      bool sendInitServerWhenClient = true);

void lockCoopUdpSessionWhenBothReady();
void stopCoopUdpPeer();

} 
