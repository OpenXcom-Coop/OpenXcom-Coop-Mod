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
#include "CoopNet.h"
#include "CoopPlayers.h"
#include "CoopLines.h"
#include "connectionTCP.h"
#include "../Engine/Logger.h"
#include <algorithm>
#include <cstring>
#include <iterator>
#include <set>

namespace OpenXcom
{

namespace CoopMessages
{

namespace
{

// Every kind of message, in alphabetical order without regard to case. PING, PONG and LEAVE_READ are not here: the
// connection itself reads them.
//    name                                   who may send it   the host passes it on to
const Kind KINDS[] = {
	{ "alien_world",                          From::Host,     Pass::No },
	{ "base_defense_choice",                  From::Client,   Pass::No },
	{ "base_defense_ok",                      From::Client,   Pass::No },
	{ "base_defense_open",                    From::Host,     Pass::No },
	{ "base_defense_shots",                   From::Host,     Pass::No },
	{ "base_equip_ptr",                       From::Anybody,  Pass::Side, SNAP_EQUIP_PTR },
	{ "base_inv_open",                        From::Anybody,  Pass::Side },
	{ "base_inv_rec",                         From::Anybody,  Pass::Side },
	{ "base_inv_state",                       From::Anybody,  Pass::Side },
	{ "battle_accept",                        From::Client,   Pass::No },
	{ "battle_leave",                         From::Client,   Pass::No },
	{ "battle_offer",                         From::Host,     Pass::No },
	{ "battle_ready",                         From::Client,   Pass::No },
	{ "battle_refuse",                        From::Client,   Pass::No },
	{ "battle_speed_report",                  From::Client,   Pass::No },
	{ "battle_speed_seats",                   From::Host,     Pass::No },
	{ "bt_ack",                               From::Host,     Pass::No },
	{ "bt_action_end",                        From::Host,     Pass::No },
	{ "bt_cancelled",                         From::Host,     Pass::No },
	{ "bt_debrief_result",                    From::Host,     Pass::No },
	{ "bt_deny",                              From::Host,     Pass::No },
	{ "bt_desync",                            From::Client,   Pass::No },
	{ "bt_end_turn_ready",                    From::Client,   Pass::No },
	{ "bt_end_turn_tally",                    From::Host,     Pass::No },
	{ "bt_equip_hold",                        From::Client,   Pass::No },
	{ "bt_equip_holds",                       From::Host,     Pass::No },
	{ "bt_equip_ptr",                         From::Anybody,  Pass::Side, SNAP_EQUIP_PTR },
	{ "bt_equip_ready",                       From::Client,   Pass::No },
	{ "bt_ev",                                From::Host,     Pass::No },
	{ "bt_fatal_vote_answer",                 From::Client,   Pass::No },
	{ "bt_intent",                            From::Client,   Pass::No },
	{ "bt_order_drop",                        From::Client,   Pass::No },
	{ "bt_resync_failed",                     From::Host,     Pass::No },
	{ "bt_scan_mark",                         From::Anybody,  Pass::Side },
	{ "campaign_begun",                       From::Host,     Pass::No },
	{ "campaign_resume",                      From::Host,     Pass::No },
	{ "campaign_start",                       From::Host,     Pass::No },
	{ "change_team",                          From::Host,     Pass::No },
	{ "chat_message",                         From::Anybody,  Pass::Others },
	{ "close_load_progress",                  From::Client,   Pass::No },
	{ "COOP_READY_CLIENT",                    From::Client,   Pass::No },
	{ "COOP_READY_CLIENT_REQUEST",            From::Host,     Pass::No },
	{ "COOP_READY_CLIENT_REQUEST_PROFILE",    From::Host,     Pass::No },
	{ "COOP_READY_HOST",                      From::Host,     Pass::No },
	{ "COOP_READY_SAVE_PROGRESS",             From::Host,     Pass::No },
	{ "coopBase",                             From::Client,   Pass::No },
	{ "coopBase2",                            From::Host,     Pass::No },
	{ "craft_list",                           From::Host,     Pass::No },
	{ "custom_battle_craft_locked",           From::Host,     Pass::No },
	{ "custom_battle_squad",                  From::Client,   Pass::No },
	{ "cutscene",                             From::Anybody,  Pass::Others },
	{ "df_request",                           From::Client,   Pass::No },
	{ "df_state",                             From::Host,     Pass::No },
	{ "faction_campaign_end",                 From::Host,     Pass::No },
	{ "faction_finale_pending",               From::Host,     Pass::No },
	{ "faction_finale_ready",                 From::Client,   Pass::No },
	{ "first_bases",                          From::Host,     Pass::No },
	{ "geo_cursor",                           From::Anybody,  Pass::Side, SNAP_GEO_CURSOR },
	{ "geo_focus",                            From::Anybody,  Pass::Others },
	{ "INIT_SERVER",                          From::Client,   Pass::No },
	{ "load_progress_busy",                   From::Host,     Pass::No },
	{ "lobby_join_refused",                   From::Host,     Pass::No },
	{ "lobby_joined",                         From::Client,   Pass::No },
	{ "lobby_press",                          From::Client,   Pass::No },
	{ "lobby_table",                          From::Host,     Pass::No },
	{ "map_result_data",                      From::Anybody,  Pass::No },
	{ "MAP_RESULT_LOAD_PROGRESS",             From::Host,     Pass::No },
	{ "MAP_RESULT_SAVE_PROGRESS",             From::Client,   Pass::No },
	{ "mission_popup",                        From::Host,     Pass::No },
	{ "monthly_report",                       From::Host,     Pass::No },
	{ "players",                              From::Host,     Pass::No },
	{ "request_load_progress",                From::Client,   Pass::No },
	{ "research_sync_option",                 From::Host,     Pass::No },
	{ "resume_ack",                           From::Client,   Pass::No },
	{ "SEND_FILE_HOST_SAVE_PROGRESS",         From::Host,     Pass::No },
	{ "SEND_FILE_HOST_TRUE_SAVE_PROGRESS",    From::Client,   Pass::No },
	{ "separate_apply",                       From::Host,     Pass::No },
	{ "separate_battle_refused",              From::Host,     Pass::No },
	{ "separate_cmd",                         From::Client,   Pass::No },
	{ "separate_cydonia_request",             From::Client,   Pass::No },
	{ "separate_fail",                        From::Host,     Pass::No },
	{ "separate_geoscape_event",              From::Host,     Pass::No },
	{ "separate_mission_research",            From::Host,     Pass::No },
	{ "separate_ok",                          From::Host,     Pass::No },
	{ "separate_restream_mark",               From::Host,     Pass::No },
	{ "separate_resync_request",              From::Client,   Pass::No },
	{ "separate_ufopedia_status",             From::Client,   Pass::No },
	{ "shared_apply",                         From::Host,     Pass::No },
	{ "shared_cmd",                           From::Client,   Pass::No },
	{ "shared_fail",                          From::Host,     Pass::No },
	{ "shared_ok",                            From::Host,     Pass::No },
	{ "shared_restream_mark",                 From::Host,     Pass::No },
	{ "shared_resync_request",                From::Client,   Pass::No },
	{ "site_watch",                           From::Host,     Pass::No },
	{ "synced_option_request",                From::Client,   Pass::No },
	{ "synced_option_set",                    From::Host,     Pass::No },
	{ "synced_options_table",                 From::Host,     Pass::No },
	{ "target_positions",                     From::Host,     Pass::No },
	{ "tcp_password",                         From::Host,     Pass::No },
	{ "time",                                 From::Anybody,  Pass::No },
	{ "ufo_popup",                            From::Host,     Pass::No },
	{ "vote_cast",                            From::Client,   Pass::No },
	{ "vote_cooldown",                        From::Host,     Pass::No },
	{ "vote_request",                         From::Client,   Pass::No },
	{ "vote_result",                          From::Host,     Pass::No },
	{ "vote_start",                           From::Host,     Pass::No },
	{ "vote_update",                          From::Host,     Pass::No },
	{ "WAIT_MAP_SENDER",                      From::Anybody,  Pass::No },
};

std::set<std::string>& logged()
{
	static std::set<std::string> names;
	return names;
}

}

const Kind* find(const std::string& name)
{
	const Kind* line = std::find_if(std::begin(KINDS), std::end(KINDS),
		[&name](const Kind& kind) { return name == kind.name; });
	return line == std::end(KINDS) ? nullptr : line;
}

bool allowed(const std::string& name, bool thisIsTheHost)
{
	const Kind* kind = find(name);
	const char* why = nullptr;
	if (!kind)
		why = "no such kind";
	else if (thisIsTheHost && kind->from == From::Host)
		why = "only a host sends it";
	else if (!thisIsTheHost && kind->from == From::Client)
		why = "only a client sends it";
	if (!why)
		return true;
	if (logged().insert(name + why).second)
		Log(LOG_WARNING) << "[coop-net] message \"" << name.substr(0, 64) << "\" dropped: " << why
			<< " (seat " << CoopNet::sender() << ")";
	return false;
}

bool onlyForSide(const Json::Value& message)
{
	return message["to"].isString() && message["to"].asString() == "side";
}

void passOn(const std::string& name, int senderSeat, const Json::Value& message)
{
	const Kind* kind = find(name);
	if (!kind || kind->pass == Pass::No)
		return;
	const bool sideOnly = kind->pass == Pass::Side || onlyForSide(message);
	const int side = CoopPlayers::player(senderSeat).side;
	for (int seat : CoopPlayers::clients())
	{
		if (seat == senderSeat || (sideOnly && CoopPlayers::player(seat).side != side))
			continue;
		if (kind->newest >= 0) // a slot for each player it comes from. The host's own states have the first ones
			CoopLines::sendNewestTo(seat, senderSeat * SNAP_COUNT + kind->newest, message.toStyledString());
		else
			CoopNet::sendTo(seat, message);
	}
}

}

}
