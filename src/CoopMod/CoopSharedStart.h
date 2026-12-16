#pragma once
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

namespace OpenXcom
{

class Game;
class SavedGame;

/**
 * The start of a new Shared campaign, before the first base is placed.
 *
 * The host streams its world at START CAMPAIGN, while it places the first base. The second player adopts it on the path
 * a resume uses and watches the site pick on its own globe (CoopSiteWatchState). Once the host has named the base, the
 * first-month setup streams the finished world, which replaces the early one.
 *
 * The world streamer has one slot, so the finished world waits until the second player has adopted the early one: a
 * host that names its base while the early world is still on its way sends the finished world right after it, and that
 * early world's acknowledgement then releases nothing (the host's wait dialog waits for the finished world's).
 */
namespace CoopSharedStart
{

/// A new Shared campaign's world before its first base is placed: month -1 and one base, with no name, at (0, 0).
bool firstBaseUnplaced(const SavedGame *save);

/// True only while the world streamed at START CAMPAIGN is written: the in-memory world writer then lets the unplaced
/// first base through (SavedGame::saveCoopToMemory). Every other write still refuses it.
bool writingEarlyWorld();

/// HOST, LobbyMenu::startCampaign, once the site pick is open: streams this world to the second player when it is a
/// new Shared campaign whose first base is unplaced and the streamer is idle.
void streamEarlyWorld(Game *game);

/// HOST, the first-month setup: true when the finished world must wait for the early world's adoption (or for the
/// streamer), in which case pump() streams it. False: stream it now, as before.
bool holdFinishedWorld(Game *game);

/// HOST, every frame: streams a held finished world once the early world is adopted and the streamer is idle.
void pump(Game *game);

/// HOST, on a world acknowledgement (`resume_ack` with adoptedWorld). True when it is the early world's and the
/// finished world already waits behind it: the acknowledgement opens nothing then.
bool earlyWorldAckSuperseded(bool adoptedWorld);

/// CLIENT, GeoscapeState::init: true when this machine holds the host's Shared world before the first base is placed,
/// so its geoscape opens the watch screen.
bool watchSitePick(Game *game);

/// Forgets the early world and a held finished world (the session ended or the second player left).
void reset();

}

}
