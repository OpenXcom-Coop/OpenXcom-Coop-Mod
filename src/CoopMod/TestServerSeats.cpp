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
// Test commands about the players of a session, one seat at a time. TEST-ONLY, reached through TestServer.
#include "TestServer.h"

#include <list>
#include <string>

#include <json/json.h>
#include <SDL.h>

#include "../Engine/Game.h"
#include "../Engine/Options.h"
#include "../Engine/State.h"
#include "../Geoscape/GeoscapeState.h"
#include "connectionTCP.h"

namespace OpenXcom
{

namespace
{

GeoscapeState* findGeoscape(Game* game)
{
	for (State* s : game->getStates())
		if (GeoscapeState* geo = dynamic_cast<GeoscapeState*>(s))
			return geo;
	return nullptr;
}

/**
 * clock_rule {speed: 0..5, partner: {speed: 0..5, ageMs = 0, away = false, hold = false, screen = -1}, hostOnly = false}
 *
 * How many 5-second steps this machine's clock runs in one tick when this player has chosen `speed` and the other player
 * is in the given state: its speed button, the age of its last heartbeat, whether that one said "away" or "hold", and the
 * screen it has open (-1 = the globe). `hostOnly` is the option that lets the host alone choose the speed.
 * No step runs, and everything that was set is put back, so many calls in a row do not disturb the game.
 * Reply {ok, steps, speed (the button that is pressed afterwards)}.
 */
void clockRule(Game* game, const Json::Value& req, Json::Value& resp)
{
	static const char* const speedNames[6] = { "_btn5Secs", "_btn1Min", "_btn5Mins", "_btn30Mins", "_btn1Hour", "_btn1Day" };
	GeoscapeState* geo = findGeoscape(game);
	connectionTCP* coop = game->getCoopMod();
	const Json::Value& partner = req["partner"];
	const int speed = req.get("speed", -1).asInt();
	const int partnerSpeed = partner.isObject() ? partner.get("speed", -1).asInt() : -1;
	if (!geo || !coop || !game->getSavedGame())
	{
		resp["error"] = "clock_rule: no globe on the stack";
		return;
	}
	if (speed < 0 || speed > 5 || partnerSpeed < 0 || partnerSpeed > 5)
	{
		resp["error"] = "clock_rule: speed and partner.speed must be 0..5";
		return;
	}

	const int speedBefore = geo->getTimeSpeedIndex();
	const std::string nameBefore = coop->peerTimeSpeedId;
	const Uint32 heardBefore = coop->lastPeerTimePacketMs.load();
	const bool awayBefore = coop->peerGeoAway, holdBefore = coop->peerGeoHold.load();
	const int screenBefore = coop->peerFocusScreen.load();
	const bool hostOnlyBefore = connectionTCP::_enable_host_only_time_speed;

	geo->setTimeSpeedIndex(speed);
	coop->peerTimeSpeedId = speedNames[partnerSpeed];
	coop->lastPeerTimePacketMs = SDL_GetTicks() - (Uint32)partner.get("ageMs", 0).asUInt();
	coop->peerGeoAway = partner.get("away", false).asBool();
	coop->peerGeoHold = partner.get("hold", false).asBool();
	coop->peerFocusScreen = partner.get("screen", -1).asInt();
	connectionTCP::_enable_host_only_time_speed = req.get("hostOnly", false).asBool();

	resp["steps"] = geo->harnessClockSteps();
	resp["speed"] = geo->getTimeSpeedIndex();

	connectionTCP::_enable_host_only_time_speed = hostOnlyBefore;
	coop->peerFocusScreen = screenBefore;
	coop->peerGeoHold = holdBefore;
	coop->peerGeoAway = awayBefore;
	coop->lastPeerTimePacketMs = heardBefore;
	coop->peerTimeSpeedId = nameBefore;
	geo->setTimeSpeedIndex(speedBefore);
	resp["ok"] = true;
}

} // namespace

/**
 * Returns true if @a cmd was one of ours (and @a resp was filled).
 */
bool TestServer::executeSeats(const std::string& cmd, const Json::Value& req, Json::Value& resp)
{
	if (cmd == "clock_rule")
	{
		clockRule(_game, req, resp);
		return true;
	}
	return false;
}

}
