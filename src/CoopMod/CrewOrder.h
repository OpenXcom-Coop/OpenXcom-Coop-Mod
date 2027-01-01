#pragma once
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
#include <vector>

namespace OpenXcom
{

class Base;
class Craft;
class Game;
class Soldier;

/**
 * The order in which the soldiers of all players leave their craft. The soldier lists of a base and of a craft show it,
 * every player can change it, and a battle places the crew in it.
 *
 * It is the order of the base's roster. In a Separate campaign the players do not hire their soldiers in turn, so a crew
 * is dealt in turn among its players, the host first, until somebody puts it into another order.
 */
namespace CrewOrder
{

/// The soldiers of a base in the order in which they leave their craft.
std::vector<Soldier*> leaving(Base* base);
/// The soldiers of a base that this machine's player may see in a list: those of all players on the same side.
std::vector<Soldier*> everyone(Game* game, Base* base);
/// The rows of a soldier list: everyone(), or the player's own soldiers alone while the player has chosen that.
std::vector<Soldier*> listed(Game* game, Base* base);

/// The soldiers dealt in turn among their players, the host first.
std::vector<Soldier*> inTurn(const std::vector<Soldier*>& soldiers);
/// The soldiers one player after the other, the host's first.
std::vector<Soldier*> inSequence(const std::vector<Soldier*>& soldiers);
/// How many players the soldiers belong to.
int players(const std::vector<Soldier*>& soldiers);
/// A list with its crews in turn (@a alternate) or one player after the other. Null for @a craft: the crews of all crafts.
std::vector<Soldier*> arranged(const std::vector<Soldier*>& order, const Craft* craft, bool alternate);

/// Puts the soldiers with these numbers into this order, on the places they hold together. The host and every replica
/// run it for the same command.
void change(Base* base, const std::vector<int>& ids);

}

}
