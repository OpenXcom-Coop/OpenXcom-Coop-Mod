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
#include "CoopAbsence.h"
#include "BattleAuthority.h"
#include "CoopNames.h"
#include "CoopPlayers.h"
#include "CoopState.h"
#include "connectionTCP.h"
#include "../Engine/Game.h"
#include "../Engine/Language.h"
#include "../Engine/Logger.h"
#include "../Menu/LoadGameState.h"
#include "../Menu/SaveGameState.h"

namespace OpenXcom
{

namespace
{

CoopSeatSet g_waited;                // the seats waitedFor() looks at
std::uint32_t g_waitedSession = 0;   // the session they belong to

void sort(int seat, CoopAbsent &absent)
{
	const CoopPlayer player = CoopPlayers::player(seat);
	if (player.state == CoopPlayerState::Free || player.playing())
		return;
	if (player.repairing)
		absent.repairing.push_back(seat);
	else if (player.connected())
		absent.loading.push_back(seat);
	else if (player.leftByChoice)
		absent.left.push_back(seat);
	else
		absent.gone.push_back(seat);
}

/// Follows the table of players: who has left the running game, and who of them plays again.
void follow()
{
	const std::uint32_t session = CoopPlayers::sessionNumber();
	// this machine came back to a game that runs: whoever does not play has been away too
	const bool returned = session != g_waitedSession;
	if (returned)
	{
		g_waitedSession = session;
		g_waited.clear();
	}
	const bool running = CoopPlayers::player(0).playing();
	for (int seat = 1; seat < COOP_MAX_SEATS; ++seat)
	{
		const CoopPlayer player = CoopPlayers::player(seat);
		if (!running || player.playing() || player.state == CoopPlayerState::Free)
			g_waited.remove(seat);
		else if (returned || player.repairing || !player.connected())
			g_waited.add(seat);
	}
}

/// Whether the window may not lie over the top screen: one that loads, saves or waits itself and closes by itself.
bool topIsBusy(Game *game)
{
	State *top = game->getStates().empty() ? nullptr : game->getStates().back();
	if (!top || dynamic_cast<LoadGameState*>(top) || dynamic_cast<SaveGameState*>(top))
		return true;
	const CoopState *dialog = dynamic_cast<CoopState*>(top);
	return dialog && (CoopState::isWorldDownloadDialog(dialog->getStateCode())
		|| dialog->getStateCode() == COOP_DLG_BATTLE_DOWNLOAD || dialog->getStateCode() == COOP_DLG_CAMPAIGN_RETURN);
}

}

/**
 * Every other player who does not play right now.
 */
CoopAbsent CoopAbsence::others()
{
	CoopAbsent absent;
	for (int seat : CoopPlayers::others())
		sort(seat, absent);
	return absent;
}

/**
 * Names the players, one line for each kind.
 * @param lang The game's language.
 * @param absent The players.
 * @return The lines, empty for nobody.
 */
std::string CoopAbsence::text(const Language *lang, const CoopAbsent &absent)
{
	std::string lines;
	auto add = [&lines](const std::string &line) { lines += (lines.empty() ? "" : "\n") + line; };
	if (!absent.repairing.empty())
		add(lang->getString("STR_COOP_REPAIRING_WITH").arg(CoopNames::ofSeats(lang, absent.repairing)));
	if (!absent.left.empty())
		add(lang->getString("STR_COOP_WAITING_FOR_LEFT", (unsigned)absent.left.size()).arg(CoopNames::ofSeats(lang, absent.left)));
	if (!absent.gone.empty())
		add(lang->getString("STR_COOP_WAITING_FOR_RECONNECT").arg(CoopNames::ofSeats(lang, absent.gone)));
	if (!absent.loading.empty())
		add(lang->getString("STR_COOP_WAITING_FOR_LOAD").arg(CoopNames::ofSeats(lang, absent.loading)));
	return lines;
}

/**
 * The players who left the running game and are not back in it.
 */
CoopAbsent CoopAbsence::waitedFor()
{
	CoopAbsent absent;
	follow();
	for (int seat : CoopPlayers::others())
		if (g_waited.has(seat))
			sort(seat, absent);
	return absent;
}

/**
 * Opens the waiting window of a client that plays, over whatever is open. The window closes by itself. The host has its
 * own window, and a client that loads already waits in one.
 * @param game The core game.
 * @param quiet Nothing of the battle is still being shown.
 */
void CoopAbsence::pump(Game *game, bool quiet)
{
	const int seat = CoopPlayers::mySeat();
	if (seat <= 0)
	{
		g_waitedSession = 0; // the next join comes back to a game, also to the same one
		return;
	}
	const CoopAbsent absent = waitedFor(); // in every frame, so that nobody's leaving is missed
	if (absent.empty() || !quiet || !connectionTCP::getCoopStatic() || !CoopPlayers::player(seat).playing() || topIsBusy(game))
		return;
	// a Custom Battle is over on its result page: each player closes that page and leaves, and nobody waits
	if (!game->getCoopMod()->getCoopCampaign() && coopBattleAuthority().phase.load() != CoopBattlePhase::Active)
		return;
	for (State *state : game->getStates())
	{
		const CoopState *dialog = dynamic_cast<CoopState*>(state);
		if (dialog && dialog->isCampaignWaitDialog())
			return;
	}
	Log(LOG_INFO) << "[coop] the game waits for another player";
	game->pushState(new CoopState(COOP_DLG_WAIT_OTHERS));
}

}
