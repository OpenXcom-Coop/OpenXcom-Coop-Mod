#pragma once
#include <string>

namespace OpenXcom
{

class SavedGame;

/**
 * Sides in a two-player PvP campaign.
 *
 * Game mode 2: the host plays X-COM and the client plays the aliens.
 * Game mode 3: the host plays the aliens and the client plays X-COM.
 * Every other mode (solo, co-op, both players on the aliens) has no alien player here.
 *
 * Helpers that take a save decide from CoopSide::gamemode(save); pass the save in hand, or nullptr.
 * This header does not include connectionTCP.h, so save-file code can use it.
 */
namespace CoopSide
{

/// True for the two PvP game modes (2 and 3).
bool isPvpMode(int gamemode);
/// True when the host plays the aliens (game mode 3).
bool hostPlaysAliens(int gamemode);

/// True when @a save's rules come from a PvP game mode (2 or 3).
bool pvpOneWorld(const SavedGame* save);

/// The game mode that decides @a save's rules: the save's own mode when it is a PvP mode, else the session's mode.
int gamemode(const SavedGame* save);

/// True when roster seat @a seat (0 = the host) plays the aliens in @a gamemode.
bool seatPlaysAliens(int gamemode, int seat);
/// True when the roster player @a playerName plays the aliens. False for a name not in the roster.
bool playerPlaysAliens(const SavedGame* save, const std::string& playerName);
/// True when this machine's player plays the aliens.
bool thisMachinePlaysAliens(const SavedGame* save);
/// True when the other player plays the aliens.
bool peerPlaysAliens(const SavedGame* save);
/// True while a campaign where the host plays the aliens on one world waits for the X-COM player's first base:
/// month -1 and no base in the host's world yet.
bool waitingForFirstXcomBase(const SavedGame* save);
/// A new Separate campaign (month zero has not run) still waits for the first base of this second player.
bool firstBaseMissing(const SavedGame* save, const std::string& player);
/// True on the X-COM player's machine in a campaign where the host plays the aliens on one world: a replica that
/// writes no save and asks the host for every battle.
bool xcomReplicaOnOneWorld(const SavedGame* save);

}

}
