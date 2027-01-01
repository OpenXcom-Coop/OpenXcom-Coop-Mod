#include "CoopSide.h"
#include <vector>
#include "connectionTCP.h"
#include "../Savegame/Base.h"
#include "../Savegame/SavedGame.h"

namespace OpenXcom
{

namespace CoopSide
{

bool isPvpMode(int gamemode)
{
	return gamemode == 2 || gamemode == 3;
}

bool hostPlaysAliens(int gamemode)
{
	return gamemode == 3;
}

int gamemode(const SavedGame* save)
{
	// A PvP save keeps its own mode, so a later session value (the host's DISCONNECT zeroes it)
	// never changes its rules. Every other save follows the session's mode.
	const int own = save ? save->getWorldGamemode() : 0;
	if (isPvpMode(own))
		return own;
	return connectionTCP::_coopGamemode;
}

bool pvpOneWorld(const SavedGame* save)
{
	return isPvpMode(gamemode(save));
}

bool seatPlaysAliens(int gamemode, int seat)
{
	if (seat < 0)
		return false;
	if (gamemode == 2)
		return seat != 0;
	if (gamemode == 3)
		return seat == 0;
	return false;
}

bool playerPlaysAliens(const SavedGame* save, const std::string& playerName)
{
	if (!save || playerName.empty())
		return false;
	const std::vector<std::string>& roster = save->getCoopPlayers();
	for (size_t seat = 0; seat < roster.size(); ++seat)
		if (roster[seat] == playerName)
			return seatPlaysAliens(gamemode(save), static_cast<int>(seat));
	return false;
}

bool thisMachinePlaysAliens(const SavedGame* save)
{
	return seatPlaysAliens(gamemode(save), connectionTCP::localSeat());
}

bool peerPlaysAliens(const SavedGame* save)
{
	return seatPlaysAliens(gamemode(save), connectionTCP::getServerOwner() ? 1 : 0);
}

bool waitingForFirstXcomBase(const SavedGame* save)
{
	return save && pvpOneWorld(save) && hostPlaysAliens(gamemode(save))
		&& save->getMonthsPassed() == -1 && save->getBases()->empty();
}

bool firstBaseMissing(const SavedGame* save, const std::string& player)
{
	if (!save || save->getCampaignType() != CoopCampaignType::Separate || save->getMonthsPassed() != -1
		|| pvpOneWorld(save))
		return false;
	for (const Base* base : *save->getBases())
		if (base && base->isOwnedByPlayer(player))
			return false;
	return true;
}

bool xcomReplicaOnOneWorld(const SavedGame* save)
{
	return save && pvpOneWorld(save) && hostPlaysAliens(gamemode(save)) && connectionTCP::isCampaignReplicaStatic();
}

}

}
