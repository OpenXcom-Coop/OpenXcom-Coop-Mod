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
#include <string>

namespace Json { class Value; }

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
 *
 * While the host places the base, it tells the second player which step it is in, and the name it has typed, whenever
 * either changes (`site_watch`, on the reliable queue, so the newest step always arrives and never goes stale): the
 * site pick, the base name pop-up, building the base (the custom initial base option: the access lift and the start
 * facilities), and done (the finished world follows). The watch screen shows it.
 *
 * The same holds for a second player that joins again while the host places, names or builds the base, and for a
 * campaign resumed from its START CAMPAIGN save, which puts the host back on its site pick: the host streams the world
 * as it is then, and sends the step it is on (with the name typed so far) as the first step.
 *
 * The second player's game never runs the first month's setup itself: only the host's finished world brings it.
 */
namespace CoopSharedStart
{

/// The steps of placing the first base, as the second player watches them.
enum PlacementStep { PLACEMENT_SITE = 0, PLACEMENT_NAMING, PLACEMENT_BUILDING, PLACEMENT_DONE };

/// The host's step, as the second player last heard it.
struct Placement
{
	PlacementStep step = PLACEMENT_SITE;
	std::string name;  ///< naming: the text in the host's name field
	double lon = 0.0;  ///< naming: the site the host picked (radians)
	double lat = 0.0;
};

/// A new Shared campaign's world before its first base is placed: month -1 and one base, with no name, at (0, 0).
bool firstBaseUnplaced(const SavedGame *save);

/// A new Shared campaign's world before its first base is named: month -1 and one base with no name. Its site is set
/// once the host has picked it (while the base name pop-up is open).
bool firstBaseUnnamed(const SavedGame *save);

/// A new Shared campaign's world before its first month: month -1 and one base, named or not (the custom initial base
/// option builds it after naming, before the first month starts).
bool beforeFirstMonth(const SavedGame *save);

/// True only while the world is written for the second player before the first base is named (at START CAMPAIGN, or
/// for a second player that joins later): the in-memory world writer then lets the unnamed first base through
/// (SavedGame::saveCoopToMemory). Every other write still refuses it.
bool writingEarlyWorld();

/// HOST, LobbyMenu::startCampaign, once the site pick is open: streams this world to the second player when it is a
/// new Shared campaign whose first base is unplaced and the streamer is idle.
void streamEarlyWorld(Game *game);

/// HOST, a second player asks for the world (`request_load_progress`, it joined again or the campaign was resumed):
/// when this host still places, names or builds the first base of a Shared campaign (its first month has not begun),
/// streams the world as it is now to that player, who watches the placement from the step the host is on. While the host
/// of a Separate campaign places its first base nothing is sent, and that player asks again. False: the caller streams
/// the world as before. The streamer must be idle.
bool streamWorldWhilePlacing(Game *game, int seat);

/// HOST, LobbyMenu::resumeCampaign: true when the resumed world is a Shared campaign saved before its first base was
/// named (the START CAMPAIGN save), so the host places the base again.
bool resumesPlacement(Game *game);

/// HOST, GeoscapeState's first-month setup: true when it runs in this co-op session, so the finished world goes to the
/// second player: a new campaign, or a resumed Shared campaign (it reaches its first month only when its first base was
/// placed after the resume).
bool firstMonthInSession(Game *game);

/// HOST, the first-month setup: from here every other player counts as loading, until that player has the finished
/// world. True when that world must wait for the early world's adoption (or for the streamer), in which case pump()
/// streams it. False: stream it now, as before.
bool holdFinishedWorld(Game *game);

/// HOST, every frame: streams a held finished world once the early world is adopted and the streamer is idle, and
/// while the early world's base is placed sends the second player the step and the typed name when either changes.
void pump(Game *game);

/// HOST, on a world acknowledgement (`resume_ack` with adoptedWorld). True when it is the early world's and the
/// finished world already waits behind it: the acknowledgement opens nothing then. When somebody else still loads, the
/// player who has acknowledged the early world is released here and watches at once.
bool earlyWorldAckSuperseded(bool adoptedWorld);

/// CLIENT, GeoscapeState::init: true when this machine holds the host's Shared world before its first month, so its
/// geoscape opens the watch screen and skips the first month's setup (the host's finished world brings it).
bool watchSitePick(Game *game);

/// CLIENT, before a streamed world replaces this machine's (LoadGameState): when it is the host's finished world
/// replacing the world from before the first month, the adopted world takes this machine's globe view (centre and
/// zoom), so the globe keeps the rotation and zoom the second player had during the placement instead of jumping to the
/// host's. Any other world keeps the view it carries.
void keepGlobeView(const SavedGame *current, SavedGame *adopted);

/// CLIENT: keeps the host's newest step (`site_watch`).
void onPlacement(const Json::Value &msg);

/// CLIENT: the host's newest step; the site pick until the host says otherwise.
const Placement &hostPlacement();

/// HOST: a player has left while the others stay.
void onPlayerLeft(int seat);

/// Forgets the early world, a held finished world and the placement steps (the session ended or the second player
/// left).
void reset();

}

}
