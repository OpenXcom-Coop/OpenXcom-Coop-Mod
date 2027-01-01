// Checks the game's room service client (src/CoopMod/connectionUDP/room_service_client.cpp) without the game: one
// side opens an unlisted room with a password, the other joins it, and both pass packets over the path they got.
//
//   room_check <service address> [<STUN host:port>]
//   room_check --party <service address>    a room that stays open for three joiners at the same time, see party()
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
#include <random>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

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

/// One player who joins the party's room on a thread of its own.
class Joiner
{
	std::thread _thread;

public:
	const std::string name;
	RendezvousClient::Result result;
	std::string error;
	bool joined = false;
	int tookMs = 0;

	Joiner(const std::string& roomId, const std::string& playerName, const std::function<bool()>& cancelRequested = nullptr) : name(playerName)
	{
		_thread = std::thread([this, roomId, cancelRequested]() {
			RendezvousClient::JoinRoomConfig cfg;
			fill(cfg, name);
			cfg.roomId = roomId;
			cfg.playerName = name;
			cfg.gameVersion = "room_check";
			cfg.modHash = "none;";
			cfg.cancelRequested = cancelRequested;
			const Clock::time_point start = Clock::now();
			joined = RoomService::joinRoomAndWait(cfg, result, &error);
			tookMs = msSince(start);
		});
	}
	~Joiner() { wait(); }

	Joiner& wait()
	{
		if (_thread.joinable())
			_thread.join();
		return *this;
	}
};

/// Three players join a room at the same moment, and one of them vanishes. The host keeps the room open:
/// it hands over the other two, tells a player too many that the game is full, refuses a name, and has a place
/// again when it gives up on the vanished one and when a player leaves. All use the host's one UDP port.
int party()
{
	std::mutex mutex;
	std::ostringstream problems;
	const auto expect = [&](bool ok, const std::string& what) {
		if (!ok)
			problems << " " << what << ";";
	};
	std::string roomId, hostError;
	std::vector<RendezvousClient::Result> arrived; // the host's game
	std::atomic<bool> stop{false}, frozen{false}, theEnd{false};
	const auto guests = std::make_shared<RoomService::Guests>();
	const uint16_t port = static_cast<uint16_t>(49152 + std::random_device()() % 16000);
	const std::string roomName = "party " + std::to_string(port);

	std::thread host([&]() {
		RoomService::KeepRoomConfig cfg;
		fill(cfg, "host");
		cfg.roomName = roomName;
		cfg.playerName = "Host";
		cfg.gameVersion = "room_check";
		cfg.modHash = "none;";
		cfg.desiredPlayers = 4;
		cfg.localUdpPort = port;
		cfg.guests = guests;
		cfg.cancelRequested = [&]() { return stop.load(); };
		cfg.onRoomCreated = [&](const std::string& id, const std::string&, uint64_t, uint32_t, uint16_t) {
			std::lock_guard<std::mutex> lock(mutex);
			roomId = id;
		};
		cfg.refusal = [&](const std::string& name) {
			if (name == "Vanishing" && !theEnd)
				frozen = true; // its offer is here
			return std::string(name == "Stranger" ? RoomService::NOT_IN_CAMPAIGN : "");
		};
		cfg.onArrived = [&](const RendezvousClient::Result& player) {
			std::lock_guard<std::mutex> lock(mutex);
			arrived.push_back(player);
		};
		RoomService::keepRoom(cfg, &hostError);
		stop = true;
	});
	std::string room;
	for (const Clock::time_point start = Clock::now(); room.empty() && !stop && msSince(start) < 10000;)
	{
		std::this_thread::sleep_for(std::chrono::milliseconds(5));
		std::lock_guard<std::mutex> lock(mutex);
		room = roomId;
	}

	// "2/4" when the list shows the room, "" when it does not, "?" when there is no list
	const auto listed = [&]() {
		RendezvousClient::ListConfig cfg;
		fill(cfg, "list");
		cfg.timeoutMs = 10000;
		std::vector<RendezvousClient::RoomInfo> rooms;
		if (!RoomService::listRooms(cfg, rooms, nullptr))
			return std::string("?");
		for (const RendezvousClient::RoomInfo& r : rooms)
		{
			if (r.name == roomName)
				return std::to_string(r.players) + "/" + std::to_string(r.maxPlayers);
		}
		return std::string();
	};
	const auto expectListed = [&](const std::string& wanted, int withinMs, const std::string& when) {
		const Clock::time_point start = Clock::now();
		std::string seen = listed();
		while (seen != wanted && msSince(start) < withinMs)
		{
			std::this_thread::sleep_for(std::chrono::milliseconds(300));
			seen = listed();
		}
		std::cout << "  list: '" << seen << "' " << when << ", " << msSince(start) << " ms" << std::endl;
		expect(seen == wanted, "the list shows '" + seen + "' in place of '" + wanted + "' " + when);
	};
	// The host's end of a joiner's connection. The host learns a moment after the joiner that it is there.
	const auto hostEnd = [&](const Joiner& joiner) {
		const Clock::time_point start = Clock::now();
		do
		{
			{
				std::lock_guard<std::mutex> lock(mutex);
				for (const RendezvousClient::Result& player : arrived)
				{
					if (player.link && player.peerPlayerName == joiner.name && player.sessionId == joiner.result.sessionId
						&& player.sessionKey == joiner.result.sessionKey && player.localPort == port)
						return player.link;
				}
			}
			std::this_thread::sleep_for(std::chrono::milliseconds(5));
		} while (msSince(start) < 2000);
		return std::shared_ptr<PacketLink>();
	};
	// The host's side and the joiner's side pass packets to each other, all given pairs at the same time.
	const auto expectPackets = [&](const std::vector<const Joiner*>& joiners, const std::string& when) {
		std::vector<std::thread> threads;
		std::vector<std::atomic<int>> finished(joiners.size());
		std::vector<size_t> counts(2 * joiners.size());
		for (size_t i = 0; i < joiners.size(); ++i)
		{
			const std::shared_ptr<PacketLink> own = hostEnd(*joiners[i]), others = joiners[i]->result.link;
			expect(own && others, "the host does not have " + joiners[i]->name + " " + when);
			if (!own || !others)
				continue;
			const char hostMark = static_cast<char>('A' + i), joinerMark = static_cast<char>('a' + i);
			finished[i] = 0;
			threads.emplace_back([&, i, own, hostMark, joinerMark]() { counts[2 * i] = exchange(*own, hostMark, joinerMark, finished[i]); });
			threads.emplace_back([&, i, others, hostMark, joinerMark]() { counts[2 * i + 1] = exchange(*others, joinerMark, hostMark, finished[i]); });
		}
		for (std::thread& t : threads)
			t.join();
		for (size_t i = 0; i < joiners.size(); ++i)
			expect(counts[2 * i] == PACKETS && counts[2 * i + 1] == PACKETS, std::to_string(counts[2 * i]) + " and "
				+ std::to_string(counts[2 * i + 1]) + " of " + std::to_string(PACKETS) + " packets of " + joiners[i]->name + " arrived " + when);
	};
	const auto expectError = [&](const std::string& name, const std::string& wanted, const std::string& when) {
		Joiner joiner(room, name);
		joiner.wait();
		expect(!joiner.joined && joiner.error == wanted, name + " " + when + ": '" + (joiner.joined ? "joined" : joiner.error) + "'");
	};

	Joiner direct(room, "Direct"), relayed(room, "Relayed");
	Joiner vanishing(room, "Vanishing", [&]() {
		while (frozen && !theEnd)
			std::this_thread::sleep_for(std::chrono::milliseconds(20));
		return theEnd.load();
	});
	const Clock::time_point joinStart = Clock::now();
	for (Joiner* joiner : {&direct, &relayed})
		expect(joiner->wait().joined, joiner->name + ": " + joiner->error);
	std::string paths;
	for (Joiner* joiner : {&direct, &relayed})
		paths += joiner->name + " in " + std::to_string(joiner->tookMs) + " ms (" + (joiner->result.link ? joiner->result.link->describe() : "none") + ") ";
	std::cout << "  " << paths << std::endl;

	expectListed("4/4", 0, "with three guests");
	expectError("Fourth", RoomService::GAME_FULL, "with three guests");
	expectPackets({&direct, &relayed}, "with three guests");
	expectListed("3/4", 45000 - msSince(joinStart), "once the host gave up on a joiner");
	expectError("Stranger", RoomService::refusalText(RoomService::NOT_IN_CAMPAIGN), "with a name of no player");
	theEnd = true;
	Joiner back(room, "Vanishing");
	expect(back.wait().joined, "Vanishing again: " + back.error);
	expectError("Fourth", RoomService::GAME_FULL, "after the return");

	direct.result.link.reset();
	{
		std::lock_guard<std::mutex> lock(mutex);
		for (RendezvousClient::Result& player : arrived)
		{
			if (player.peerPlayerName == direct.name)
				player.link.reset();
		}
	}
	expectListed("3/4", 5000, "after one left");
	expectPackets({&relayed, &back}, "after one left");
	Joiner again(room, "Direct");
	expect(again.wait().joined, "Direct again: " + again.error);
	expectPackets({&relayed, &back, &again}, "with everybody back");

	stop = true;
	host.join();
	std::this_thread::sleep_for(std::chrono::milliseconds(1000));
	expectError("Fourth", "room not found", "after the room closed");
	expect(guests->count() == 3, "the host counts " + std::to_string(guests->count()) + " guests");

	const bool passed = problems.str().empty();
	std::cout << (passed ? "PASS" : "FAIL") << " party: " << paths << (passed ? "" : ":") << problems.str()
		<< (passed ? "" : " host: " + hostError) << std::endl;
	return passed ? 0 : 1;
}

int main(int argc, char** argv)
{
	bool isListOnly = false, isParty = false;
	for (int i = 1; i < argc; ++i)
	{
		const std::string arg = argv[i];
		if (arg == "--list")
			isListOnly = true;
		else if (arg == "--party")
			isParty = true;
		else if (arg == "--key" && i + 1 < argc)
			key = argv[++i];
		else
			(service.empty() ? service : stun) = arg;
	}
	if (service.empty())
	{
		std::cout << "usage: room_check [--list | --party] <service address> [<STUN host:port>] [--key <the service's public key>]" << std::endl;
		return 2;
	}
	if (isListOnly)
		return listOnly();
	if (isParty)
		return party();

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
