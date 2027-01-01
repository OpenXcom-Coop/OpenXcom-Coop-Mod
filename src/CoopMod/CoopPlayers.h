#pragma once
/*
 * Copyright 2010-2016 OpenXcom Developers.
 * Copyright 2023-2026 XComCoopTeam (https://www.moddb.com/mods/openxcom-coop-mod)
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
#include <cstdint>
#include <functional>
#include <initializer_list>
#include <string>
#include <vector>
#include <json/json.h>

namespace OpenXcom
{

/// How many players a game has room for, the host included. Seat 0 is the host, the clients are 1 to 3.
const int COOP_MAX_SEATS = 4;

enum class CoopPlayerState
{
	Free,    // nobody has this place
	Joining, // let in, not in the lobby yet
	Lobby,
	Loading, // gets or loads a world or a battle
	Playing,
	Gone     // belongs to the game and is not connected
};

/// Why a player cannot come into a game.
enum class CoopRefusal
{
	None,
	NoName,        // empty, or only blanks
	NameInUse,     // somebody with this name is here
	NotInCampaign, // a campaign belongs to the players it was started with
	Started,       // a battle without a campaign runs, and it was started without this player
	Full
};

/// One place at the table.
struct CoopPlayer
{
	int seat = -1;
	std::string name;
	CoopPlayerState state = CoopPlayerState::Free;
	int side = 0;              // FACTION_PLAYER (0) or FACTION_HOSTILE (1)
	int pingMs = -1;           // -1 = not known, and for the machine's own row
	bool leftByChoice = false; // only with Gone: that player pressed DISCONNECT
	bool repairing = false;    // the host is sending this player a fresh copy, because its own was wrong
	/// The player is here now.
	bool connected() const { return state != CoopPlayerState::Free && state != CoopPlayerState::Gone; }
	/// The player has the world (or the battle) and is not loading.
	bool playing() const { return state == CoopPlayerState::Playing; }
};

/// What a player last said about the globe's clock.
struct CoopClock
{
	std::string speed;     // the pressed speed button, "" = none
	bool away = false;     // another screen covers that player's globe
	bool hold = false;     // that player has a popup open and asks for the clock to stand still
	int screen = -1;       // the screen the player is in: a button of the globe's toolbar (0 to 5), -1 = on the globe
	unsigned heardAt = 0;  // SDL_GetTicks() of the last word from the globe, 0 = none yet
};

/// Something happened to one player. Sent on the game thread of every machine, after the table has changed.
struct CoopPlayerEvent
{
	enum Kind
	{
		Joined,        // has a seat: in the lobby, or back in a running game (and still loads)
		Left,          // the connection is gone
		Loaded,        // has its world or battle
		RepairStarted, // the host sends this player a fresh copy
		RepairEnded,   // ok says whether the copy is right now
		Moved,         // has another seat than before: `from`. Only in a lobby, when a player with a lower seat has left
		SessionEnded   // the host left, or this machine left (seat = -1)
	};
	Kind kind = SessionEnded;
	int seat = -1;
	bool ok = true;
	int from = -1;
	std::string name; // whose: after Left in a lobby the table has somebody else on that seat already
};

/**
 * Who plays: the table of seats that every machine of a session has. The host changes it and sends it to the clients
 * on each change. All functions are for the game thread, except where a line says otherwise.
 */
namespace CoopPlayers
{

/// This machine's seat. -1 = no seat yet, or no session. Any thread.
int mySeat();
/// The row of @a seat. A free row for an empty place or a wrong number.
CoopPlayer player(int seat);
/// The name at @a seat, "" for an empty place. Any thread.
std::string name(int seat);
/// The seat of the player @a name, -1 when no such player is in the table.
int seatOf(const std::string& name);
/// How many places are taken, the host and the players who are Gone included. Any thread.
int count();
/// All taken places, in the order of the seats.
std::vector<int> seats();
/// All taken places without this machine's.
std::vector<int> others();
/// All taken places without the host's.
std::vector<int> clients();
/// Who is here now, this machine included.
std::vector<int> connected();
/// Who belongs to the game and is not here.
std::vector<int> missing();
/// Who is here but gets or loads a world or a battle.
std::vector<int> loading();
/// The taken places of one side: FACTION_PLAYER (0) or FACTION_HOSTILE (1).
std::vector<int> onSide(int side);
/// Any thread.
bool isConnected(int seat);
/// True when nobody is missing and nobody loads: the game may go on.
bool allPlaying();
/// The clock of the player at @a seat. A client knows the other clients' from the host. Not for this machine's own seat.
CoopClock clock(int seat);
/// The speed that counts for @a seat: "" while the player is away or has not been heard from for three messages, so the clock stands.
std::string clockSpeed(int seat);
/// The random number of this game session, the same on all of its machines. 0 = no session. Any thread.
std::uint32_t sessionNumber();

/// Registers @a what for the events of every player. Once, for the life of the program.
void listen(std::function<void(const CoopPlayerEvent&)> what);

}

/// Which players have answered something.
class CoopSeatSet
{
public:
	void add(int seat) { if (valid(seat)) _bits |= 1u << seat; }
	void remove(int seat) { if (valid(seat)) _bits &= ~(1u << seat); }
	void clear() { _bits = 0; }
	bool empty() const { return _bits == 0; }
	bool has(int seat) const { return valid(seat) && (_bits & (1u << seat)) != 0; }
	/// True when every one of @a seats has answered.
	bool hasAll(const std::vector<int>& seats) const { return without(seats).empty(); }
	/// Those of @a seats that have not answered.
	std::vector<int> without(const std::vector<int>& seats) const
	{
		std::vector<int> open;
		for (int seat : seats)
			if (!has(seat))
				open.push_back(seat);
		return open;
	}
private:
	static bool valid(int seat) { return seat >= 0 && seat < COOP_MAX_SEATS; }
	unsigned _bits = 0;
};

/**
 * How the connection code keeps the table. Nothing else calls these. Game thread.
 */
namespace CoopPlayersKeeper
{

/// The host opens a game: seat 0 is @a hostName. The names of a saved game after the first one are players who are not
/// here yet, and nobody else can take their places. An empty list leaves all places free. @a campaign: is that game a
/// campaign, or a custom battle? It makes the text for somebody else who tries.
void startHost(const std::string& hostName, const std::vector<std::string>& savedNames, bool campaign);
/// The host lets @a name in: its own place in the game, else the lowest free one. -1 = there is none.
int admit(const std::string& name);
/// The seat that admit() would give to @a name, -1 = there is none.
int placeFor(const std::string& name);
/// Why @a name cannot come in now. Any thread.
CoopRefusal refusalFor(const std::string& name);
/// What the player reads then.
std::string refusalText(CoopRefusal why);
/// The game has started, a campaign or a battle without one: from now on a player who leaves keeps the place, and nobody new gets in.
void setStarted(bool started, bool campaign = false);
/// Whether the places belong to their players: then a missing one can come back, and nobody else gets in. Any thread.
bool hasStarted();
/// The connected players of @a seats go to @a state. A state that is already there changes nothing.
void setState(const std::vector<int>& seats, CoopPlayerState state);
/// The host sends @a seat a fresh copy. The player loads until endRepair(); @a ok = the copy is right now.
void beginRepair(int seat);
void endRepair(int seat, bool ok);
/// The connection of @a seat has ended. Before the start the players behind it move up, so that the seats never have a gap; afterwards the
/// player is Gone and keeps the place.
void left(int seat, bool byChoice);
/// The session ends on this machine.
void end();

/// Tells the clients everything again, for the times their messages take. The host calls it now and then.
void refresh();
/// A player's own "time" message.
void heardTime(int seat, const Json::Value& message);
/// A player opened a screen of the globe's toolbar.
void heardScreen(int seat, int screen);
/// For the tests: what a player last said, without a message.
void setClock(int seat, const CoopClock& clock);
/// The host writes every client's clock into its own "time" message, when there is more than one client to tell.
void writeClocks(Json::Value& message);
/// A client takes the other clients' clocks from the host's "time" message.
void adoptClocks(const Json::Value& message);

/// A client takes its seat and the table from the host's answer. False when the answer has no seat in it.
bool startClient(const Json::Value& answer);
/// A client takes a newer table (kind "players").
void adopt(const Json::Value& message);
/// The host writes the seat, the session's number and the table into the answer to the player who joins.
void writeAnswer(Json::Value& answer, int seat);

}

}
