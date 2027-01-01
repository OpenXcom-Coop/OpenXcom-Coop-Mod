/*
 * Copyright 2010-2026 OpenXcom Developers.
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
#include "CoopSharedStart.h"
#include "CoopNet.h"
#include "CoopPlayers.h"
#include "CoopStreams.h"
#include "SeparateEcon.h"
#include "connectionTCP.h"
#include "../Engine/Game.h"
#include "../Engine/Logger.h"
#include "../Engine/State.h"
#include "../Geoscape/BaseNameState.h"
#include "../Geoscape/BuildNewBaseState.h"
#include "../Geoscape/GeoscapeState.h"
#include "../Savegame/Base.h"
#include "../Savegame/SavedGame.h"

namespace OpenXcom
{

namespace CoopSharedStart
{

namespace
{

/// HOST: the players who got the early world and have not acknowledged it yet.
CoopSeatSet g_earlyWorldAt;
/// HOST: the finished world waits for that acknowledgement (or for the streamer).
bool g_finishedWorldHeld = false;
/// HOST: the early world is being written right now.
bool g_writingEarlyWorld = false;
/// HOST: the early world went out and the host has not finished placing its base: the second player watches.
bool g_placementWatched = false;
/// HOST: the last step sent to the second player (null = none yet).
Json::Value g_placementSent;
/// CLIENT: the host's newest step.
Placement g_hostPlacement;

const char *stepName(PlacementStep step)
{
	switch (step)
	{
	case PLACEMENT_NAMING: return "naming";
	case PLACEMENT_BUILDING: return "building";
	case PLACEMENT_DONE: return "done";
	default: return "site";
	}
}

/**
 * HOST: the step of placing the first base this machine is in, from its screens: the base name pop-up, else the site
 * pick, else (the base named) building the base while the first month has not begun and the geoscape is not on top
 * (the custom initial base option's access lift, start facilities and base screens), else done.
 */
PlacementStep hostStep(Game *game, std::string &name)
{
	const SavedGame *save = game->getSavedGame();
	const Base *base = save->getBases()->front();
	const BaseNameState *naming = nullptr;
	bool picking = false;
	for (State *state : game->getStates())
	{
		if (const BaseNameState *n = dynamic_cast<const BaseNameState*>(state))
			naming = n;
		else if (dynamic_cast<const BuildNewBaseState*>(state))
			picking = true;
	}
	if (naming)
	{
		name = naming->getName();
		return PLACEMENT_NAMING;
	}
	if (picking || base->getName().empty())
		return PLACEMENT_SITE;
	const State *top = game->getStates().empty() ? nullptr : game->getStates().back();
	if (save->getMonthsPassed() == -1 && !dynamic_cast<const GeoscapeState*>(top))
		return PLACEMENT_BUILDING;
	return PLACEMENT_DONE;
}

/**
 * HOST: sends the second player the step of placing the first base and the typed name when either changed. Stops
 * once the step is done.
 */
void pumpPlacement(Game *game)
{
	if (!g_placementWatched || !game || !game->getCoopMod() || !connectionTCP::getServerOwner() || !game->getSavedGame()
		|| game->getSavedGame()->getBases()->empty())
	{
		return;
	}
	std::string name;
	const PlacementStep step = hostStep(game, name);
	const Base *base = game->getSavedGame()->getBases()->front();
	Json::Value msg(Json::objectValue);
	msg["state"] = "site_watch";
	msg["step"] = stepName(step);
	msg["name"] = name;
	msg["lon"] = step == PLACEMENT_NAMING ? base->getLongitude() : 0.0;
	msg["lat"] = step == PLACEMENT_NAMING ? base->getLatitude() : 0.0;
	if (msg == g_placementSent)
		return;
	if (g_placementSent.get("step", "").asString() != msg["step"].asString())
	{
		Log(LOG_INFO) << "[coop-shared] the second player watches the first base being placed: " << stepName(step);
	}
	g_placementSent = msg;
	game->getCoopMod()->sendTCPPacketData(msg.toStyledString());
	if (step == PLACEMENT_DONE)
		g_placementWatched = false;
}

/// HOST: a Shared campaign whose first base this machine places itself (not PvP, which has no such base).
bool hostPlacesFirstBase(Game *game)
{
	connectionTCP *coop = game ? game->getCoopMod() : nullptr;
	return coop && connectionTCP::getServerOwner() && coop->isSharedCampaign()
		&& coop->getCoopGamemode() != 2 && coop->getCoopGamemode() != 3;
}

/**
 * HOST: streams this world, whose first base is not named yet, to a player or to all others (-1). Its acknowledgement then comes
 * before the finished world goes out, and the second player watches the placement: the step this host is on goes out
 * on the next frame, whatever was sent before.
 * @return True when the world streams.
 */
bool streamPlacementWorld(Game *game, int seat)
{
	g_writingEarlyWorld = true;
	game->getCoopMod()->streamSharedWorldToClient(seat);
	g_writingEarlyWorld = false;
	bool streaming = false;
	for (int receiver : seat > 0 ? std::vector<int>{ seat } : CoopPlayers::clients())
	{
		if (!CoopStreams::busy(receiver))
			continue;
		g_earlyWorldAt.add(receiver);
		streaming = true;
	}
	g_placementWatched = g_placementWatched || streaming;
	g_placementSent = Json::Value();
	return streaming;
}

}

bool firstBaseUnplaced(const SavedGame *save)
{
	if (!save || save->getCampaignType() != CoopCampaignType::Shared || save->getMonthsPassed() != -1
		|| save->getBases()->size() != 1)
	{
		return false;
	}
	const Base *base = save->getBases()->front();
	return base->getName().empty() && base->getLongitude() == 0 && base->getLatitude() == 0;
}

bool firstBaseUnnamed(const SavedGame *save)
{
	return beforeFirstMonth(save) && save->getBases()->front()->getName().empty();
}

bool beforeFirstMonth(const SavedGame *save)
{
	return save && save->getCampaignType() == CoopCampaignType::Shared && save->getMonthsPassed() == -1
		&& save->getBases()->size() == 1;
}

bool writingEarlyWorld()
{
	return g_writingEarlyWorld;
}

void streamEarlyWorld(Game *game)
{
	g_earlyWorldAt.clear();
	g_finishedWorldHeld = false;
	g_placementWatched = false;
	if (!hostPlacesFirstBase(game) || !firstBaseUnplaced(game->getSavedGame()))
	{
		return;
	}
	if (connectionTCP::coopWorldStreamBusy())
	{
		Log(LOG_WARNING) << "[coop-shared] the world is not streamed at START CAMPAIGN: the streamer is busy";
		return;
	}
	// the second player watches the placement from here: the steps go out from the next frame on
	const bool streaming = streamPlacementWorld(game, -1);
	Log(LOG_INFO) << "[coop-shared] the world goes to the second player while the first base is placed: "
		<< (streaming ? "streaming" : "FAILED");
}

bool streamWorldWhilePlacing(Game *game, int seat)
{
	if (SeparateEcon::worldWaitsForHostBase(game, seat))
	{
		return true;
	}
	// the caller answers a busy streamer itself, so the streamer is idle here
	if (!hostPlacesFirstBase(game) || !beforeFirstMonth(game->getSavedGame()))
	{
		return false;
	}
	const bool streaming = streamPlacementWorld(game, seat);
	Log(LOG_INFO) << "[coop-shared] the second player asks for the world while the first base is placed: "
		<< (streaming ? "streaming" : "FAILED") << "; it watches from the step the host is on";
	return true;
}

bool resumesPlacement(Game *game)
{
	return hostPlacesFirstBase(game) && firstBaseUnnamed(game->getSavedGame());
}

bool firstMonthInSession(Game *game)
{
	connectionTCP *coop = game ? game->getCoopMod() : nullptr;
	return connectionTCP::session.lobbyMode == 1
		|| (connectionTCP::session.lobbyMode == 2 && coop && coop->isSharedCampaign());
}

bool holdFinishedWorld(Game *game)
{
	connectionTCP *coop = game ? game->getCoopMod() : nullptr;
	if (!coop || !connectionTCP::getServerOwner() || !coop->isSharedCampaign())
		return false;
	// whoever watched until now waits for the finished world: BEGIN shows when the last player has loaded it
	CoopPlayersKeeper::setState(CoopPlayers::clients(), CoopPlayerState::Loading);
	if (g_earlyWorldAt.empty() && !connectionTCP::coopWorldStreamBusy())
		return false;
	g_finishedWorldHeld = true;
	Log(LOG_INFO) << "[coop-shared] the finished world waits until the second player has adopted the world from START"
		" CAMPAIGN (adopted=" << g_earlyWorldAt.empty() << " streamerBusy=" << connectionTCP::coopWorldStreamBusy() << ")";
	return true;
}

void pump(Game *game)
{
	pumpPlacement(game);
	if (!g_finishedWorldHeld || !g_earlyWorldAt.empty() || !game || !game->getCoopMod() || !connectionTCP::getServerOwner()
		|| connectionTCP::coopWorldStreamBusy())
	{
		return;
	}
	g_finishedWorldHeld = false;
	// the host's wait dialog waits for this world's acknowledgement, not an earlier one
	connectionTCP::session.resumeAck = false;
	game->getCoopMod()->streamSharedWorldToClient();
	Log(LOG_INFO) << "[coop-shared] the finished world streams after the world from START CAMPAIGN was adopted";
}

bool earlyWorldAckSuperseded(bool adoptedWorld)
{
	if (!adoptedWorld || !g_earlyWorldAt.has(CoopNet::sender()) || !connectionTCP::getServerOwner())
		return false;
	const int seat = CoopNet::sender();
	g_earlyWorldAt.remove(seat);
	if (!g_finishedWorldHeld)
	{
		// Somebody else still loads or is away: this player watches the host at once. The release for everybody comes
		// when the last one is here, and a player who watches already ignores it.
		for (int other : CoopPlayers::clients())
		{
			if (other == seat || CoopPlayers::player(other).playing())
				continue;
			Json::Value begun;
			begun["state"] = "campaign_begun";
			CoopNet::sendTo(seat, begun);
			Log(LOG_INFO) << "[coop-shared] seat " << seat << " watches the first base being placed, others still load";
			break;
		}
		return false;
	}
	Log(LOG_INFO) << "[coop-shared] the world from START CAMPAIGN adopted after the base was named; the finished world"
		" follows";
	return true;
}

bool watchSitePick(Game *game)
{
	connectionTCP *coop = game ? game->getCoopMod() : nullptr;
	return coop && coop->isCampaignReplica() && coop->isSharedCampaign() && beforeFirstMonth(game->getSavedGame());
}

void keepGlobeView(const SavedGame *current, SavedGame *adopted)
{
	if (connectionTCP::getServerOwner() || !adopted || !beforeFirstMonth(current)
		|| adopted->getCampaignType() != CoopCampaignType::Shared || beforeFirstMonth(adopted))
	{
		return;
	}
	adopted->setGlobeLongitude(current->getGlobeLongitude());
	adopted->setGlobeLatitude(current->getGlobeLatitude());
	adopted->setGlobeZoom(current->getGlobeZoom());
	Log(LOG_INFO) << "[coop-shared] the finished world keeps this player's globe view: lon " << current->getGlobeLongitude()
		<< " lat " << current->getGlobeLatitude() << " zoom " << current->getGlobeZoom();
}

void onPlacement(const Json::Value &msg)
{
	if (connectionTCP::getServerOwner())
		return;
	const std::string step = msg.get("step", "").asString();
	g_hostPlacement.step = step == "naming" ? PLACEMENT_NAMING : step == "building" ? PLACEMENT_BUILDING
		: step == "done" ? PLACEMENT_DONE : PLACEMENT_SITE;
	g_hostPlacement.name = msg.get("name", "").asString();
	g_hostPlacement.lon = msg.get("lon", 0.0).asDouble();
	g_hostPlacement.lat = msg.get("lat", 0.0).asDouble();
}

const Placement &hostPlacement()
{
	return g_hostPlacement;
}

void onPlayerLeft(int seat)
{
	g_earlyWorldAt.remove(seat);
}

void reset()
{
	g_earlyWorldAt.clear();
	g_finishedWorldHeld = false;
	g_writingEarlyWorld = false;
	g_placementWatched = false;
	g_placementSent = Json::Value();
	g_hostPlacement = Placement();
}

}

}
