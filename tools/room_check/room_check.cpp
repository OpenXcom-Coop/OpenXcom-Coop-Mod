// Checks the game's room service client (src/CoopMod/connectionUDP/room_service_client.cpp) without the game: one
// side opens an unlisted room with a password, the other joins it, and both pass packets over the path they got.
//
//   room_check <service address> [<STUN host:port>]
//   room_check --list <service address>     only asks for the list of rooms
//
// For example against the stand-in for the service, which needs no network:
//
//   py -3 tools/room_check/run_with_stub.py <the built room_check>
//
// Prints one PASS or FAIL line with the times. Exit status 0 when it passes.

#include "../../src/CoopMod/connectionUDP/packet_link.h"
#include "../../src/CoopMod/connectionUDP/room_service_client.h"

#include <atomic>
#include <chrono>
#include <iostream>
#include <mutex>
#include <set>
#include <sstream>
#include <string>
#include <thread>

#undef main // SDL's headers rename it

using namespace OpenXcom;

namespace
{

typedef std::chrono::steady_clock Clock;

const int PACKETS = 100;
const size_t PACKET_SIZE = 1200;

int msSince(Clock::time_point start)
{
	return static_cast<int>(std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - start).count());
}

/// What the program was started with.
std::string service, stun, key;

void fill(RendezvousClient::CommonConfig& cfg, const std::string& name)
{
	static std::mutex printing;
	cfg.serverHost = service;
	cfg.stunServer = stun;
	cfg.serviceKey = key;
	cfg.log = [name](const std::string& line) {
		std::lock_guard<std::mutex> lock(printing);
		std::cout << "  " << name << ": " << line << std::endl;
	};
}

/// Sends numbered packets and counts the different ones that arrive from the other side.
size_t exchange(PacketLink& link, char own, char other, std::atomic<int>& finished)
{
	std::set<int> arrived;
	const Clock::time_point start = Clock::now();
	bool all = false;
	for (int sent = 0; msSince(start) < 10000 && finished.load() < 2; ++sent)
	{
		std::string packet(PACKET_SIZE, own);
		packet[1] = static_cast<char>(sent % PACKETS);
		link.send(packet.data(), packet.size());
		while (link.receive(packet))
		{
			if (packet.size() == PACKET_SIZE && packet[0] == other)
				arrived.insert(packet[1]);
		}
		if (!all && arrived.size() == PACKETS)
		{
			all = true;
			++finished;
		}
		std::this_thread::sleep_for(std::chrono::milliseconds(2));
	}
	return arrived.size();
}

}

int listOnly()
{
	bool passed = true;
	for (int i = 0; i < 3; ++i) // the first call opens the connection, the others use it again
	{
		RendezvousClient::ListConfig cfg;
		fill(cfg, "list");
		cfg.timeoutMs = 10000;
		std::vector<RendezvousClient::RoomInfo> rooms;
		std::string error;
		const Clock::time_point start = Clock::now();
		const bool ok = RoomService::listRooms(cfg, rooms, &error);
		std::cout << (ok ? "PASS" : "FAIL") << " list: " << rooms.size() << " rooms in " << msSince(start) << " ms " << error << std::endl;
		passed = passed && ok;
	}
	return passed ? 0 : 1;
}

int main(int argc, char** argv)
{
	bool isListOnly = false;
	for (int i = 1; i < argc; ++i)
	{
		const std::string arg = argv[i];
		if (arg == "--list")
			isListOnly = true;
		else if (arg == "--key" && i + 1 < argc)
			key = argv[++i];
		else
			(service.empty() ? service : stun) = arg;
	}
	if (service.empty())
	{
		std::cout << "usage: room_check [--list] <service address> [<STUN host:port>] [--key <the service's public key>]" << std::endl;
		return 2;
	}
	if (isListOnly)
		return listOnly();

	std::mutex mutex;
	std::string roomId, hostToken, hostError, joinError, wrongError;
	std::atomic<bool> hosting{true}, stop{false};
	RendezvousClient::Result host, joiner;
	bool hosted = false;

	const Clock::time_point start = Clock::now();
	std::atomic<int> openMs{0};
	std::thread hostThread([&]() {
		RendezvousClient::CreateRoomConfig cfg;
		fill(cfg, "host");
		cfg.roomName = "room_check";
		cfg.playerName = "Host";
		cfg.password = "a password";
		cfg.listed = false;
		cfg.gameVersion = "room_check";
		cfg.modHash = "none;";
		cfg.cancelRequested = [&]() { return stop.load(); };
		cfg.onRoomCreated = [&](const std::string& id, const std::string& token, uint64_t, uint32_t, uint16_t) {
			std::lock_guard<std::mutex> lock(mutex);
			roomId = id;
			hostToken = token;
			openMs = msSince(start);
		};
		hosted = RoomService::createRoomAndWait(cfg, host, &hostError);
		hosting = false;
	});
	while (hosting && openMs == 0)
		std::this_thread::sleep_for(std::chrono::milliseconds(5));

	RendezvousClient::JoinRoomConfig cfg;
	fill(cfg, "joiner");
	{
		std::lock_guard<std::mutex> lock(mutex);
		cfg.roomId = roomId;
	}
	cfg.playerName = "Joiner";
	cfg.gameVersion = "room_check";
	cfg.modHash = "none;";
	cfg.password = "another password";
	RendezvousClient::Result refused;
	const bool wrongIsRefused = !RoomService::joinRoomAndWait(cfg, refused, &wrongError) && wrongError == "wrong room password";

	cfg.password = "a password";
	const Clock::time_point joinStart = Clock::now();
	const bool joined = RoomService::joinRoomAndWait(cfg, joiner, &joinError);
	const int joinMs = msSince(joinStart);
	if (!joined)
		stop = true;
	hostThread.join();

	size_t toHost = 0, toJoiner = 0;
	bool closed = false;
	if (joined && hosted)
	{
		std::atomic<int> finished{0};
		std::thread other([&]() { toHost = exchange(*host.link, 'h', 'j', finished); });
		toJoiner = exchange(*joiner.link, 'j', 'h', finished);
		other.join();
		RendezvousClient::RoomControlConfig close;
		fill(close, "host");
		close.timeoutMs = 5000;
		close.hostToken = hostToken;
		closed = RoomService::closeRoom(close, nullptr);
	}

	std::ostringstream problems;
	if (!hosted)
		problems << " host: " << hostError << ";";
	if (!wrongIsRefused)
		problems << " a wrong password: '" << wrongError << "';";
	if (!joined)
		problems << " joiner: " << joinError << ";";
	if (joined && hosted)
	{
		if (host.sessionKey != joiner.sessionKey || host.sessionId != joiner.sessionId || host.sessionId == 0)
			problems << " the session keys differ;";
		if (host.peerPlayerName != "Joiner" || joiner.peerPlayerName != "Host")
			problems << " the names are " << host.peerPlayerName << " and " << joiner.peerPlayerName << ";";
		if (toHost != PACKETS || toJoiner != PACKETS)
			problems << " " << toHost << " and " << toJoiner << " of " << PACKETS << " packets arrived;";
		if (!closed)
			problems << " closing the room failed;";
	}
	const bool passed = problems.str().empty();
	std::cout << (passed ? "PASS" : "FAIL") << " room_check: room opened in " << openMs << " ms, joined in " << joinMs << " ms";
	if (joiner.link)
		std::cout << " (" << joiner.link->describe() << ")";
	std::cout << (passed ? "" : ":") << problems.str() << std::endl;
	return passed ? 0 : 1;
}
