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
#include <vector>

namespace Json { class Value; }

namespace OpenXcom
{

class Game;

/**
 * What every machine shows about the players in a lobby: who has pressed READY, and what each player owns. A campaign or a
 * battle starts only when everybody has pressed READY, and a setting that changes afterwards takes READY back for all.
 *
 * The host keeps the table and sends it on every change (`lobby_table`). A client sends its own button (`lobby_press`),
 * and before a custom battle, where every machine has a world of its own, what it owns there.
 * The table has a number that goes up whenever READY is taken back. A press carries the number of the table it was made
 * for, so a press that crosses a changed setting on its way does not count.
 *
 * A lobby is open for this from the moment the game is hosted until the start: also while the host is in the battle
 * settings. Over a running game (RESUME GAME) nobody needs READY, and the table shows what the players own by now.
 *
 * With more than two players it also tells who comes and goes: the host gets a window, the other players a line in the chat.
 */
namespace CoopLobby
{

/// Is this session still before its start, so that READY counts?
bool beforeStart(Game *game);

/// What the player in @a seat owns, for the DETAILS line of the lobby. Empty until the host has said it. An alien player
/// of a campaign reads the balance that its other screens show, and nothing about bases and crafts.
std::string worthText(int seat);

/// Has the player in @a seat pressed READY?
bool ready(int seat);
/// The players who are in the lobby and have not pressed READY.
std::vector<int> notReady();
/// Their names, as one text.
std::string notReadyNames(Game *game);
/// This machine's player has no name (empty, or only blanks), and can neither host nor join.
bool nameMissing(Game *game);
/// The name this player typed in the server list, in this game or an earlier one. "" = none yet.
std::string savedName();
/// The name this machine hosts the loaded world under: a Custom Battle of more than two players belongs to the players in its
/// save, and the first one is its host. Else the name this player typed.
std::string hostName(Game *game);
/// HOST: who has left the lobby while other players stay, as one text, for the window about it.
std::string leftNames(Game *game);
/// HOST: a Custom Battle that one player began alone is hosted to go on with others, and its soldiers are still all the
/// host's.
bool soloBattle(Game *game);
/// HOST: deals the soldiers of such a battle over the players who are here, when the battle goes on.
void dealSoloBattle(Game *game);
/// HOST: may the campaign or the battle start? Looks for a changed setting first.
bool everybodyReady(Game *game);
/// HOST: a click gave a player another team, which is a changed setting like any other.
void teamPicked();
/// The last change of a setting took READY back, and this player has not pressed it again.
bool settingsChanged();

/// This player presses READY or takes it back.
void press(Game *game, bool on);
/// Once per frame on every machine: players who came or left, changed settings, the table.
void tick(Game *game);
/// Handles this module's messages. False: the message is another one.
bool onMessage(Game *game, const std::string &kind, const Json::Value &message);
/// The session is over.
void reset();

/// TEST-ONLY: press READY by itself in every lobby. Off in a game that no test drives.
void testAutoReady(bool on);
/// TEST-ONLY: a press of testAutoReady() is still on its way.
bool testAutoReadyPending(Game *game);

}

}
