#include "CoopSide.h"
#include <vector>
#include "CoopLines.h"
#include "CoopNet.h"
#include "CoopPlayers.h"
#include "connectionTCP.h"
#include "../Engine/Yaml.h"
#include "../Savegame/Base.h"
#include "../Savegame/SavedGame.h"

namespace OpenXcom
{

namespace CoopSide
{

namespace
{

/// The session's list, or empty. It counts only while it belongs to the game mode in force (listOrMode), so code that
/// sets the mode alone, such as the resets to 0 and 1, needs no line for it.
SeatSides g_sessionList;

/// @a list when it belongs to @a gamemode, else the sides that mode stands for.
SeatSides listOrMode(const SeatSides& list, int gamemode)
{
	return !list.empty() && modeOf(list) == gamemode ? list : sidesOfMode(gamemode);
}

/// While the lobby still waits for players: whoever joins gets the side that the game mode gives its seat, and when somebody
/// leaves, the ones behind move up with their sides. Every machine does this for itself, with the same result.
void followPlayers(const CoopPlayerEvent& event)
{
	const bool joined = event.kind == CoopPlayerEvent::Joined;
	const int mode = connectionTCP::_coopGamemode;
	if ((!joined && event.kind != CoopPlayerEvent::Left) || mode < 2
		|| connectionTCP::session.lobbyMode == 2 || connectionTCP::session.customBattleResumePending)
		return;
	SeatSides list = listOrMode(g_sessionList, mode);
	if (joined)
	{
		if (list.of(event.seat) == Side::None)
			list.set(event.seat, sidesOfMode(mode).of(event.seat));
		setSession(mode, list);
		return;
	}
	if (CoopPlayers::player(event.seat).state == CoopPlayerState::Gone)
		return; // the game runs, and the place stays that player's
	const int left = static_cast<int>(CoopPlayers::seats().size());
	SeatSides now;
	for (int seat = 0; seat < left; ++seat)
		now.set(seat, list.of(seat < event.seat ? seat : seat + 1));
	// a host who is alone again keeps the game mode for the next one
	if (left < 2)
		setSession(mode);
	else
		setSession(modeOf(now), now);
}

const bool g_heardPlayers = (CoopPlayers::listen(followPlayers), true);

Side sideFromName(const std::string& name)
{
	if (name == sideName(Side::Xcom))
		return Side::Xcom;
	if (name == sideName(Side::Aliens))
		return Side::Aliens;
	return Side::None;
}

/// The names of a list, without the empty places at its end.
std::vector<std::string> namesOf(const SeatSides& list)
{
	std::vector<std::string> names;
	for (int seat = 0; seat < MAX_SEATS; ++seat)
	{
		if (list.of(seat) == Side::None)
			continue;
		names.resize(seat);
		names.push_back(sideName(list.of(seat)));
	}
	return names;
}

SeatSides listFrom(const std::vector<std::string>& names)
{
	SeatSides list;
	for (size_t seat = 0; seat < names.size(); ++seat)
		list.set(static_cast<int>(seat), sideFromName(names[seat]));
	return list;
}

}

Side SeatSides::of(int seat) const
{
	return seat >= 0 && seat < MAX_SEATS ? seats[seat] : Side::None;
}

void SeatSides::set(int seat, Side side)
{
	if (seat >= 0 && seat < MAX_SEATS)
		seats[seat] = side;
}

bool SeatSides::empty() const
{
	for (Side side : seats)
		if (side != Side::None)
			return false;
	return true;
}

SeatSides sidesOfMode(int gamemode)
{
	SeatSides list;
	for (int seat = 0; seat < MAX_SEATS; ++seat)
	{
		const bool aliens = gamemode == 4 || (gamemode == 2 && seat != 0) || (gamemode == 3 && seat == 0);
		list.set(seat, aliens ? Side::Aliens : Side::Xcom);
	}
	return list;
}

int modeOf(const SeatSides& sides)
{
	bool xcom = false, aliens = false;
	for (Side side : sides.seats)
	{
		xcom = xcom || side == Side::Xcom;
		aliens = aliens || side == Side::Aliens;
	}
	if (xcom && aliens)
		return sides.of(0) == Side::Aliens ? 3 : 2;
	if (aliens)
		return 4;
	return xcom ? 1 : 0;
}

bool modeSaysAll(const SeatSides& sides)
{
	const SeatSides fromMode = sidesOfMode(modeOf(sides));
	for (int seat = 0; seat < MAX_SEATS; ++seat)
		if (sides.of(seat) != Side::None && sides.of(seat) != fromMode.of(seat))
			return false;
	return true;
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

SeatSides sides(const SavedGame* save)
{
	// The list comes from where the mode comes from.
	if (save && isPvpMode(save->getWorldGamemode()))
		return listOrMode(save->getWorldSides(), save->getWorldGamemode());
	return listOrMode(g_sessionList, connectionTCP::_coopGamemode);
}

Side sideOf(const SavedGame* save, int seat)
{
	return sides(save).of(seat);
}

Side mySide(const SavedGame* save)
{
	return sideOf(save, connectionTCP::localSeat());
}

bool sameSide(const SavedGame* save, int seatA, int seatB)
{
	const SeatSides list = sides(save);
	return list.of(seatA) != Side::None && list.of(seatA) == list.of(seatB);
}

std::vector<int> seatsOnSide(const SavedGame* save, Side side)
{
	std::vector<int> found;
	const SeatSides list = sides(save);
	const int players = save && !save->getCoopPlayers().empty()
		? static_cast<int>(save->getCoopPlayers().size()) : connectionTCP::seatCount();
	for (int seat = 0; seat < players && seat < MAX_SEATS; ++seat)
		if (list.of(seat) == side)
			found.push_back(seat);
	return found;
}

void setSession(int gamemode, const SeatSides& list)
{
	connectionTCP::_coopGamemode = gamemode;
	g_sessionList = modeOf(list) == gamemode && !modeSaysAll(list) ? list : SeatSides();
}

SeatSides sessionList()
{
	return modeOf(g_sessionList) == connectionTCP::_coopGamemode ? g_sessionList : SeatSides();
}

void writeMessage(Json::Value& message, const SavedGame* save)
{
	message["gamemode"] = gamemode(save);
	const SeatSides list = sides(save);
	if (modeSaysAll(list))
		return;
	Json::Value names(Json::arrayValue);
	for (const std::string& name : namesOf(list))
		names.append(name);
	message["sides"] = names;
}

void readMessage(const Json::Value& message)
{
	std::vector<std::string> names;
	const Json::Value& sent = message["sides"];
	if (sent.isArray())
		for (const Json::Value& name : sent)
			names.push_back(name.isString() ? name.asString() : std::string());
	setSession(message["gamemode"].asInt(), listFrom(names));
}

void writeSave(YAML::YamlNodeWriter& writer, const SavedGame* save)
{
	const SeatSides list = sides(save);
	if (!modeSaysAll(list))
		writer.write("coopSides", namesOf(list));
}

SeatSides readSave(const YAML::YamlNodeReader& reader)
{
	std::vector<std::string> names;
	reader.tryRead("coopSides", names);
	return listFrom(names);
}

bool isPvpMode(int gamemode)
{
	return gamemode == 2 || gamemode == 3;
}

bool hostPlaysAliens(int gamemode)
{
	return gamemode == 3;
}

bool pvpOneWorld(const SavedGame* save)
{
	return isPvpMode(gamemode(save));
}

bool seatPlaysAliens(const SavedGame* save, int seat)
{
	return pvpOneWorld(save) && sideOf(save, seat) == Side::Aliens;
}

bool seatPlaysAliens(int gamemode, int seat)
{
	return isPvpMode(gamemode) && listOrMode(g_sessionList, gamemode).of(seat) == Side::Aliens;
}

bool playerPlaysAliens(const SavedGame* save, const std::string& playerName)
{
	if (!save || playerName.empty())
		return false;
	const std::vector<std::string>& roster = save->getCoopPlayers();
	for (size_t seat = 0; seat < roster.size(); ++seat)
		if (roster[seat] == playerName)
			return seatPlaysAliens(save, static_cast<int>(seat));
	return false;
}

bool thisMachinePlaysAliens(const SavedGame* save)
{
	return seatPlaysAliens(save, connectionTCP::localSeat());
}

bool peerPlaysAliens(const SavedGame* save)
{
	return seatPlaysAliens(save, connectionTCP::getServerOwner() ? 1 : 0);
}

bool waitingForFirstXcomBase(const SavedGame* save)
{
	return save && pvpOneWorld(save) && seatPlaysAliens(save, 0)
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
	return save && pvpOneWorld(save) && seatPlaysAliens(save, 0) && mySide(save) == Side::Xcom
		&& connectionTCP::isCampaignReplicaStatic();
}

bool seatHasAlly(const SavedGame* save, int seat)
{
	for (int ally : seatsOnSide(save, sideOf(save, seat)))
		if (ally != seat)
			return true;
	return false;
}

bool mySideHasOthers()
{
	const int me = CoopPlayers::mySeat();
	const SavedGame* save = connectionTCP::getStaticSave();
	for (int seat : CoopPlayers::connected())
		if (seat != me && sameSide(save, seat, me))
			return true;
	return false;
}

void sendToMySide(const Json::Value& message)
{
	const int me = CoopPlayers::mySeat();
	if (me != 0)
	{
		CoopNet::sendToHost(message);
		return;
	}
	const SavedGame* save = connectionTCP::getStaticSave();
	for (int seat : CoopPlayers::clients())
		if (sameSide(save, seat, me))
			CoopNet::sendTo(seat, message);
}

void sendNewestToMySide(connectionTCP* coop, int slot, const Json::Value& message)
{
	const int me = CoopPlayers::mySeat();
	const std::string text = message.toStyledString();
	if (me != 0)
	{
		if (coop)
			coop->sendCoopSnapshot(slot, text);
		return;
	}
	const SavedGame* save = connectionTCP::getStaticSave();
	for (int seat : CoopPlayers::clients())
		if (sameSide(save, seat, me))
			CoopLines::sendNewestTo(seat, slot, text);
}

bool isFromMySide(const Json::Value& message)
{
	// A client gets everything from the host; what the host passes on names the player who sent it.
	const int from = CoopPlayers::mySeat() == 0 ? CoopNet::sender() : message.get("seat", 0).asInt();
	return sameSide(connectionTCP::getStaticSave(), from, CoopPlayers::mySeat());
}

const char* sideName(Side side)
{
	switch (side)
	{
	case Side::Xcom: return "xcom";
	case Side::Aliens: return "alien";
	default: return "";
	}
}

}

}
