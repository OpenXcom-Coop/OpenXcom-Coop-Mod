#pragma once
#include <string>
#include <vector>

namespace Json { class Value; }

namespace OpenXcom
{

// Declared inside OpenXcom, where Engine/Yaml.h defines them.
namespace YAML { class YamlNodeReader; class YamlNodeWriter; }

class SavedGame;
class connectionTCP;

/**
 * The side every player plays: X-COM or the aliens.
 *
 * A game has up to four seats, seat 0 is the host. The list of sides says for every seat which side its player picked.
 * It is kept in the session, travels in the messages that carry the game mode, and is written to every save.
 *
 * The game mode sums the list up, and gives the list where none is stored:
 *   0, 1  every player on X-COM
 *   2     the host plays X-COM, everybody else the aliens
 *   3     the host plays the aliens, everybody else X-COM
 *   4     every player on the aliens (custom battles)
 * With two players that is every split there is, so a list is only stored and sent when it differs from this one.
 * Messages and saves without a list are read by their game mode.
 *
 * A side is what the player picked, not the faction of the units on the map: with every player on the aliens the engine
 * plays them as its player faction.
 *
 * Helpers that take a save decide for that save's game; pass the save in hand, or nullptr for the session.
 * This header does not include connectionTCP.h, so save-file code can use it.
 */
namespace CoopSide
{

/// The side of one seat. None: no player has this seat.
enum class Side { None, Xcom, Aliens };

/// The number of seats in one game.
constexpr int MAX_SEATS = 4;

/// The balance that an alien player of a PvP campaign reads wherever X-COM's would stand.
constexpr int FUNDS_SHOWN_TO_ALIENS = 1000;

/// The side of every seat of one game.
struct SeatSides
{
	Side seats[MAX_SEATS] = { Side::None, Side::None, Side::None, Side::None };

	/// The side of @a seat, None for a number that is no seat.
	Side of(int seat) const;
	/// Gives @a seat a side. Does nothing for a number that is no seat.
	void set(int seat, Side side);
	/// True when no seat has a side.
	bool empty() const;
};

/// The list a game mode stands for (see above). All four seats have a side in it.
SeatSides sidesOfMode(int gamemode);
/// The game mode that sums @a sides up: 1 to 4, or 0 for an empty list.
int modeOf(const SeatSides& sides);
/// True when the game mode alone gives every seat of @a sides its side, so nothing has to be stored.
bool modeSaysAll(const SeatSides& sides);

/// The game mode that decides @a save's rules: the save's own mode when it is a PvP mode, else the session's mode.
int gamemode(const SavedGame* save);
/// The side of every seat in @a save's game.
SeatSides sides(const SavedGame* save);
/// The side of the player in @a seat (0 = the host). None for a number that is no seat.
Side sideOf(const SavedGame* save, int seat);
/// The side of this machine's player.
Side mySide(const SavedGame* save);
/// True when the players in both seats have a side and it is the same one.
bool sameSide(const SavedGame* save, int seatA, int seatB);
/// The seats of the players on @a side, in order.
std::vector<int> seatsOnSide(const SavedGame* save, Side side);

/// Sets the session's game mode and its list. An empty list takes the sides from the mode.
void setSession(int gamemode, const SeatSides& list = SeatSides());
/// The session's list. Empty when the game mode says it all.
SeatSides sessionList();
/// Writes the game mode and, when the mode does not say it all, the list of @a save's game into a message.
void writeMessage(Json::Value& message, const SavedGame* save);
/// Takes the session's game mode and list from a message.
void readMessage(const Json::Value& message);
/// Writes the list into a save's body when the game mode there does not say it all.
void writeSave(YAML::YamlNodeWriter& writer, const SavedGame* save);
/// The list in a save's body. Empty when there is none.
SeatSides readSave(const YAML::YamlNodeReader& reader);

/// True for the two game modes with players on both sides (2 and 3).
bool isPvpMode(int gamemode);
/// True when the host plays the aliens and another player X-COM (game mode 3).
bool hostPlaysAliens(int gamemode);

/// True when @a save's game has players on both sides.
bool pvpOneWorld(const SavedGame* save);

/// True when roster seat @a seat (0 = the host) plays the aliens against X-COM players.
bool seatPlaysAliens(const SavedGame* save, int seat);
/// The same for the session, when its game mode is @a gamemode; for another mode, what that mode stands for.
bool seatPlaysAliens(int gamemode, int seat);
/// True when the roster player @a playerName plays the aliens. False for a name not in the roster.
bool playerPlaysAliens(const SavedGame* save, const std::string& playerName);
/// True when this machine's player plays the aliens against X-COM players.
bool thisMachinePlaysAliens(const SavedGame* save);
/// True when the other player of a two-player game plays the aliens against X-COM players.
bool peerPlaysAliens(const SavedGame* save);
/// True while a campaign where the host plays the aliens on one world waits for the X-COM player's first base:
/// month -1 and no base in the host's world yet.
bool waitingForFirstXcomBase(const SavedGame* save);
/// A new Separate campaign (month zero has not run) still waits for the first base of this second player.
bool firstBaseMissing(const SavedGame* save, const std::string& player);
/// True on an X-COM player's machine in a campaign where the host plays the aliens on one world: a replica that
/// writes no save and asks the host for every battle.
bool xcomReplicaOnOneWorld(const SavedGame* save);

/// True when another player of @a save's game, connected or not, is on the side of the player in @a seat.
bool seatHasAlly(const SavedGame* save, int seat);
/// True when a connected player other than this machine's plays on this machine's side.
bool mySideHasOthers();
/// Sends a message that the other side must not see: the host to the clients on its side, a client to the host, which
/// passes it on by its line in CoopMessages.cpp. What the host gets this way from the other side is for isFromMySide().
void sendToMySide(const Json::Value& message);
/// The same for a value of which only the newest matters (connectionTCP::sendCoopSnapshot()).
void sendNewestToMySide(connectionTCP* coop, int slot, const Json::Value& message);
/// While a message is handled: True when a player on this machine's side sent it.
bool isFromMySide(const Json::Value& message);

/// The name of a side in messages, saves and test answers: "xcom", "alien", or "" for None.
const char* sideName(Side side);

}

}
