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
#include "connectionTCP.h"
#include "../Engine/Game.h"
#include "../Engine/Logger.h"
#include "../Savegame/Base.h"
#include "../Savegame/SavedGame.h"

namespace OpenXcom
{

namespace CoopSharedStart
{

namespace
{

/// HOST: the early world went out and the second player has not acknowledged it yet.
bool g_earlyWorldPending = false;
/// HOST: the finished world waits for that acknowledgement (or for the streamer).
bool g_finishedWorldHeld = false;
/// HOST: the early world is being written right now.
bool g_writingEarlyWorld = false;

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

bool writingEarlyWorld()
{
	return g_writingEarlyWorld;
}

void streamEarlyWorld(Game *game)
{
	connectionTCP *coop = game ? game->getCoopMod() : nullptr;
	g_earlyWorldPending = false;
	g_finishedWorldHeld = false;
	if (!coop || !connectionTCP::getServerOwner() || !coop->isSharedCampaign() || connectionTCP::no_bases
		|| coop->getCoopGamemode() == 2 || coop->getCoopGamemode() == 3 || !firstBaseUnplaced(game->getSavedGame()))
	{
		return;
	}
	if (connectionTCP::coopWorldStreamBusy())
	{
		Log(LOG_WARNING) << "[coop-shared] the world is not streamed at START CAMPAIGN: the streamer is busy";
		return;
	}
	g_writingEarlyWorld = true;
	coop->streamSharedWorldToClient();
	g_writingEarlyWorld = false;
	g_earlyWorldPending = connectionTCP::coopWorldStreamBusy();
	Log(LOG_INFO) << "[coop-shared] the world goes to the second player while the first base is placed: "
		<< (g_earlyWorldPending ? "streaming" : "FAILED");
}

bool holdFinishedWorld(Game *game)
{
	connectionTCP *coop = game ? game->getCoopMod() : nullptr;
	if (!coop || !connectionTCP::getServerOwner() || !coop->isSharedCampaign()
		|| (!g_earlyWorldPending && !connectionTCP::coopWorldStreamBusy()))
	{
		return false;
	}
	g_finishedWorldHeld = true;
	Log(LOG_INFO) << "[coop-shared] the finished world waits until the second player has adopted the world from START"
		" CAMPAIGN (adopted=" << !g_earlyWorldPending << " streamerBusy=" << connectionTCP::coopWorldStreamBusy() << ")";
	return true;
}

void pump(Game *game)
{
	if (!g_finishedWorldHeld || g_earlyWorldPending || !game || !game->getCoopMod() || !connectionTCP::getServerOwner()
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
	if (!adoptedWorld || !g_earlyWorldPending || !connectionTCP::getServerOwner())
		return false;
	g_earlyWorldPending = false;
	if (!g_finishedWorldHeld)
		return false;
	Log(LOG_INFO) << "[coop-shared] the world from START CAMPAIGN adopted after the base was named; the finished world"
		" follows";
	return true;
}

bool watchSitePick(Game *game)
{
	connectionTCP *coop = game ? game->getCoopMod() : nullptr;
	return coop && coop->isCampaignReplica() && coop->isSharedCampaign() && firstBaseUnplaced(game->getSavedGame());
}

void reset()
{
	g_earlyWorldPending = false;
	g_finishedWorldHeld = false;
	g_writingEarlyWorld = false;
}

}

}
