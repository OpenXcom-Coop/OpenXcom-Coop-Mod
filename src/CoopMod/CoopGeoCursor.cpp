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
#include "CoopGeoCursor.h"
#include <algorithm>
#include <string>
#include <typeinfo>
#include "connectionTCP.h"
#include "CoopPlayerColours.h"
#include "../Engine/Game.h"
#include "../Engine/Screen.h"
#include "../Engine/State.h"
#include "../Engine/Surface.h"
#include "../Geoscape/BuildNewBaseState.h"
#include "../Geoscape/GeoscapeState.h"
#include "../Geoscape/Globe.h"
#include "../Geoscape/SelectDestinationState.h"
#include "../Interface/Cursor.h"

namespace OpenXcom
{

namespace CoopGeoCursor
{

namespace
{

const int SEATS = 4;

/// What the lane has done on this machine. Main thread only (the network pump and the test server both run there).
int g_sent = 0;
int g_received = 0;
int g_dropped = 0;
Json::Value g_last(Json::objectValue);  ///< the last snapshot sent ({} = none yet)
Uint32 g_lastSentAt = 0;                ///< when it was sent (SDL ticks)
Json::Value g_partner[SEATS];           ///< each partner seat's newest snapshot (null = never heard)
Uint32 g_heardAt[SEATS] = {};           ///< when it arrived (SDL ticks)

/// True in a session whose partners see the cursor: Shared and Separate, never PvP.
bool sharedSession()
{
	return connectionTCP::_coopGamemode != 2 && connectionTCP::_coopGamemode != 3;
}

const char *screenName(Screen screen)
{
	switch (screen)
	{
	case SCREEN_GEOSCAPE: return "geoscape";
	case SCREEN_SITE: return "site";
	case SCREEN_DESTINATION: return "destination";
	default: return "";
	}
}

/// The globe screen @a state is, or SCREEN_NONE.
Screen screenOf(State *state)
{
	if (dynamic_cast<GeoscapeState*>(state))
		return SCREEN_GEOSCAPE;
	if (dynamic_cast<BuildNewBaseState*>(state))
		return SCREEN_SITE;
	if (dynamic_cast<SelectDestinationState*>(state))
		return SCREEN_DESTINATION;
	return SCREEN_NONE;
}

/// The geoscape on the state stack: every globe screen drives its globe.
GeoscapeState *geoscapeOf(Game *game)
{
	for (State *state : game->getStates())
	{
		if (GeoscapeState *geo = dynamic_cast<GeoscapeState*>(state))
			return geo;
	}
	return nullptr;
}

bool inside(const Surface *surface, int x, int y)
{
	return x >= surface->getX() && x < surface->getX() + surface->getWidth()
		&& y >= surface->getY() && y < surface->getY() + surface->getHeight();
}

double fraction(int at, int start, int length)
{
	return length > 0 ? std::min(1.0, std::max(0.0, (at - start) / (double)length)) : 0.0;
}

Json::Value rect(const Surface *surface)
{
	Json::Value r(Json::objectValue);
	r["x"] = surface->getX();
	r["y"] = surface->getY();
	r["w"] = surface->getWidth();
	r["h"] = surface->getHeight();
	return r;
}

}

/**
 * Maps this machine's mouse on its top screen. Over the planet means inside the globe's surface and on its visible
 * disc: the test the globe's own mouse handling makes (InteractiveSurface::handle's bounds, then Globe::cartToPolar
 * giving a number). Anywhere else is the side panel when inside it and the globe area otherwise.
 * @param game The game.
 * @return The snapshot, its seat this machine's.
 */
Snapshot sample(Game *game)
{
	Snapshot s;
	s.seat = connectionTCP::localSeat();
	State *top = game && !game->getStates().empty() ? game->getStates().back() : nullptr;
	const Screen screen = screenOf(top);
	GeoscapeState *geo = screen != SCREEN_NONE ? geoscapeOf(game) : nullptr;
	if (!geo || !game->getCursor())
		return s;
	s.on = true;
	s.screen = screen;
	const int x = game->getCursor()->getX();
	const int y = game->getCursor()->getY();
	const Globe *globe = geo->getGlobe();
	if (inside(globe, x, y))
	{
		double lon, lat;
		globe->cartToPolar((Sint16)x, (Sint16)y, &lon, &lat);
		if (lon == lon && lat == lat)
		{
			s.planet = true;
			s.lon = lon;
			s.lat = lat;
			return s;
		}
	}
	const Surface *panel = geo->getSidePanel();
	const Surface *area = inside(panel, x, y) ? panel : globe;
	s.region = area == panel ? REGION_PANEL : REGION_GLOBE;
	s.fx = fraction(x, area->getX(), area->getWidth());
	s.fy = fraction(y, area->getY(), area->getHeight());
	return s;
}

/**
 * The snapshot as it travels.
 * @param snapshot The snapshot.
 * @return {seat, on, screen, planet, lon, lat, region, fx, fy}.
 */
Json::Value toJson(const Snapshot &snapshot)
{
	Json::Value v(Json::objectValue);
	v["seat"] = snapshot.seat;
	v["on"] = snapshot.on;
	v["screen"] = screenName(snapshot.screen);
	v["planet"] = snapshot.planet;
	v["lon"] = snapshot.lon;
	v["lat"] = snapshot.lat;
	v["region"] = snapshot.region == REGION_PANEL ? "panel" : "globe";
	v["fx"] = snapshot.fx;
	v["fy"] = snapshot.fy;
	return v;
}

/**
 * Sends this machine's snapshot while a Shared or Separate partner is connected: when it changed and the last one
 * went at least MIN_INTERVAL_MS ago, again every KEEPALIVE_MS while on a globe screen, and once with on false after
 * the player leaves the globe screens.
 * @param game The game.
 */
void pump(Game *game)
{
	if (!game || !game->getCoopMod() || !CoopPlayerColours::sessionLive() || !sharedSession())
		return;
	Json::Value msg = toJson(sample(game));
	msg["state"] = "geo_cursor";
	const bool on = msg["on"].asBool();
	const Uint32 now = SDL_GetTicks();
	const Uint32 since = now - g_lastSentAt;
	const bool changed = msg != g_last;
	if (!on && !g_last.get("on", false).asBool())
		return;
	if ((changed && since >= MIN_INTERVAL_MS) || (on && since >= KEEPALIVE_MS))
	{
		g_last = msg;
		g_lastSentAt = now;
		++g_sent;
		game->getCoopMod()->sendCoopSnapshot(SNAP_GEO_CURSOR, msg.toStyledString());
	}
}

/**
 * Keeps a partner's snapshot as that seat's newest.
 * @param msg The `geo_cursor` message.
 */
void onMessage(const Json::Value &msg)
{
	const int seat = msg.get("seat", -1).asInt();
	if (!sharedSession() || seat < 0 || seat >= SEATS || seat == connectionTCP::localSeat())
	{
		++g_dropped;
		return;
	}
	Json::Value snapshot = msg;
	snapshot.removeMember("state");
	g_partner[seat] = snapshot;
	g_heardAt[seat] = SDL_GetTicks();
	++g_received;
}

/**
 * A partner seat's newest snapshot.
 * @param seat The seat.
 * @param out The snapshot.
 * @param ageMs How long ago it arrived.
 * @return False when that seat was never heard.
 */
bool partner(int seat, Snapshot &out, Uint32 &ageMs)
{
	if (seat < 0 || seat >= SEATS || g_partner[seat].isNull())
		return false;
	const Json::Value &v = g_partner[seat];
	const std::string screen = v.get("screen", "").asString();
	out = Snapshot();
	out.seat = seat;
	out.on = v.get("on", false).asBool();
	out.screen = screen == "geoscape" ? SCREEN_GEOSCAPE : screen == "site" ? SCREEN_SITE
		: screen == "destination" ? SCREEN_DESTINATION : SCREEN_NONE;
	out.planet = v.get("planet", false).asBool();
	out.lon = v.get("lon", 0.0).asDouble();
	out.lat = v.get("lat", 0.0).asDouble();
	out.region = v.get("region", "").asString() == "panel" ? REGION_PANEL : REGION_GLOBE;
	out.fx = std::min(1.0, std::max(0.0, v.get("fx", 0.0).asDouble()));
	out.fy = std::min(1.0, std::max(0.0, v.get("fy", 0.0).asDouble()));
	ageMs = SDL_GetTicks() - g_heardAt[seat];
	return true;
}

/**
 * Whether a partner seat's cursor is on a globe screen now.
 * @param seat The seat.
 * @param out Its newest snapshot.
 * @return True when that snapshot is on and younger than STALE_MS.
 */
bool partnerOn(int seat, Snapshot &out)
{
	Uint32 ageMs = 0;
	return partner(seat, out, ageMs) && out.on && ageMs < STALE_MS;
}

/**
 * TEST-ONLY: what the lane has done and what this machine's mouse maps to now.
 * @param game The game.
 * @return sent, received, dropped, last (the last snapshot sent), partners (per partner seat: snapshot, ageMs), own
 * (this machine's mapping now), mouse, scale (window pixels per picture pixel and the black bands), globe and panel
 * (their rects, while a geoscape is on the stack), localSeat.
 */
Json::Value probe(Game *game)
{
	Json::Value r(Json::objectValue);
	r["sent"] = g_sent;
	r["received"] = g_received;
	r["dropped"] = g_dropped;
	r["last"] = g_last;
	Json::Value partners(Json::objectValue);
	const Uint32 now = SDL_GetTicks();
	for (int seat = 0; seat < SEATS; ++seat)
	{
		if (g_partner[seat].isNull())
			continue;
		Json::Value p(Json::objectValue);
		p["snapshot"] = g_partner[seat];
		p["ageMs"] = (Json::UInt)(now - g_heardAt[seat]);
		partners[std::to_string(seat)] = p;
	}
	r["partners"] = partners;
	r["own"] = toJson(sample(game));
	r["localSeat"] = connectionTCP::localSeat();
	if (game && game->getCursor())
	{
		Json::Value mouse(Json::arrayValue);
		mouse.append(game->getCursor()->getX());
		mouse.append(game->getCursor()->getY());
		r["mouse"] = mouse;
	}
	if (game && game->getScreen())
	{
		Json::Value scale(Json::objectValue);
		scale["x"] = game->getScreen()->getXScale();
		scale["y"] = game->getScreen()->getYScale();
		scale["left"] = game->getScreen()->getCursorLeftBlackBand();
		scale["top"] = game->getScreen()->getCursorTopBlackBand();
		r["scale"] = scale;
	}
	if (GeoscapeState *geo = game ? geoscapeOf(game) : nullptr)
	{
		r["globe"] = rect(geo->getGlobe());
		r["panel"] = rect(geo->getSidePanel());
	}
	State *top = game && !game->getStates().empty() ? game->getStates().back() : nullptr;
	r["top"] = top ? typeid(*top).name() : "";
	r["ok"] = true;
	return r;
}

}

}
