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

namespace OpenXcom
{

class Language;

/**
 * Lists of player names as a sentence needs them: "Anna", "Anna and Ben", "Anna, Ben and Carl". Every window and message
 * that names one or more players uses these, so a list reads the same everywhere:
 * tr("STR_COOP_WAITING_FOR_EQUIP").arg(CoopNames::ofSeats(_game->getLanguage(), missing)).
 */
namespace CoopNames
{
	/// Puts names into one list, in the given order. No name gives an empty text.
	std::string list(const Language *lang, const std::vector<std::string> &names);
	/// Puts the names of these seats into one list. A seat whose name is not known reads "Player 3".
	std::string ofSeats(const Language *lang, const std::vector<int> &seats);
	/// The text @a id with the list of @a names at its {0}. The text @a idNoNames while there is no name to show.
	std::string sentence(const Language *lang, const std::string &id, const std::string &idNoNames, const std::vector<std::string> &names);
}

}
