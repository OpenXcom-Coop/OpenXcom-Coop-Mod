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
#include <json/json.h>

namespace OpenXcom
{

class Game;

/**
 * Live gear on the base inventory screens of a co-op campaign. While several players show the same pile (the same pile key
 * of coopBasePresenceScreen), every screen shows what each of their soldiers carries, and all piles count the same.
 *
 * One of these players leads: the one with the lowest seat. The host needs no open screen for it. Every other player sends
 * the leader the gear of its own soldiers after each change (`base_inv_rec`). The leader rebuilds them from its pile, in the
 * order of arrival, and tells everybody the gear it then holds (`base_inv_state`). So the last item of a kind goes to one
 * soldier, the same on every screen. When the leader changes, everybody sends its soldiers once more.
 * Nothing here writes the world: the OK of each screen saves that player's soldiers as before.
 */
namespace CoopBaseGear
{

/// A `base_inv_open`, `base_inv_rec` or `base_inv_state` of another player.
void onMessage(Game* game, const std::string& state, const Json::Value& message);
/// Both, every frame.
void pump(Game* game);

}

}
