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
#include "CoopBaseGear.h"
#include <algorithm>
#include <iterator>
#include <map>
#include <set>
#include <utility>
#include <vector>
#include <SDL.h>
#include "connectionTCP.h"
#include "CoopArbiter.h"
#include "CoopNet.h"
#include "CoopPlayers.h"
#include "SharedEcon.h"
#include "../Battlescape/Inventory.h"
#include "../Battlescape/InventoryState.h"
#include "../Engine/Game.h"
#include "../Engine/Logger.h"
#include "../Engine/State.h"
#include "../Savegame/Base.h"
#include "../Savegame/BattleUnit.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Soldier.h"

// The messages, all reliable and in order:
//   base_inv_open  {key, seat, reply}              the pile this player's base screen shows ("" = none). Without reply: answer.
//   base_inv_rec   {key, seat, to, seq, full, units: [{id, gear}]}   own soldiers, to the leader @a to. full: tell me everything.
//   base_inv_state {key, seat, acks: {seat: seq}, full, units}       from the leader: what changed, or everything.
// gear is the text of InventoryState::coopGearOf(). A player's own soldier waits for the answer to the last rec that carried
// it. A rebuild that comes out short asks for everything, kFullTriesMax times in a row at most. A Separate campaign's screen
// shows its player's soldiers only: the gear of another player's soldier is taken off the pile instead
// (InventoryState::coopHiddenSoldiers).

namespace OpenXcom
{

namespace CoopBaseGear
{

namespace
{

typedef std::pair<int, std::string> SoldierGear; // soldier id, gear

const Uint32 PASS_MS = 100;
const Uint32 AWAIT_MS = 1500; // a new leader waits this long for the soldiers of the others
const int FULL_TRIES_MAX = 3;
const size_t INBOX_MAX = 256;

std::string g_sentKey;             // the pile this machine last announced
std::map<int, std::string> g_keys; // seat -> the pile that player last announced
int g_leader = -1;                 // who leads on g_sentKey. -1 = nobody else shows it
Uint32 g_lastPass = 0;
std::vector<Json::Value> g_inbox;  // base_inv_rec and base_inv_state, for the pump
std::map<int, std::string> g_sent; // soldier id -> the gear last sent or rebuilt. The leader: every soldier, the others: their own
// the leader
std::map<int, int> g_acks;         // seat -> the last rec applied
std::map<int, int> g_acksSent;
std::set<int> g_force;             // soldiers for the next pass: a rec that did not fit
bool g_fullDue = false;            // the next pass sends every soldier
std::set<int> g_awaited;           // players whose soldiers have not come since this machine leads
Uint32 g_leadsSince = 0;
std::vector<Json::Value> g_recs;   // recs that wait for the awaited ones
// the others
int g_seq = 0;                     // the last rec sent, never reset
std::map<int, int> g_unitSeq;      // soldier id -> the rec that last carried it
bool g_fullAsked = false;
int g_fullTries = 0;               // full answers in a row that came out short

// The registered base screen anywhere on the stack, covered too, while its battle is the save's.
InventoryState* openScreen(Game* game)
{
	const void* screen = coopBaseScreen();
	if (!game || !screen || !game->getSavedGame())
		return nullptr;
	for (State* s : game->getStates())
	{
		if (s == screen)
		{
			InventoryState* st = dynamic_cast<InventoryState*>(s);
			return st && st->coopBattle() && st->coopBattle() == game->getSavedGame()->getSavedBattle() ? st : nullptr;
		}
	}
	return nullptr;
}

BattleUnit* unitOf(InventoryState* st, int soldierId)
{
	for (BattleUnit* u : *st->coopBattle()->getUnits())
	{
		const Soldier* s = u ? u->getGeoscapeSoldier() : nullptr;
		if (s && s->getId() == soldierId)
			return u;
	}
	return nullptr;
}

// A soldier that this screen does not show, but that takes from the same pile (InventoryState::coopHidesSoldier).
const Soldier* hiddenSoldier(Game* game, InventoryState* st, int soldierId)
{
	if (!st->coopHidesSoldier(soldierId))
		return nullptr;
	for (Base* b : *game->getSavedGame()->getBases())
		for (const Soldier* s : *b->getSoldiers())
			if (s->getId() == soldierId)
				return s;
	return nullptr;
}

// The gear of every soldier on the pile of @a st, shown or not.
std::vector<SoldierGear> allGear(InventoryState* st)
{
	std::vector<SoldierGear> out;
	for (BattleUnit* u : *st->coopBattle()->getUnits())
	{
		const Soldier* s = u ? u->getGeoscapeSoldier() : nullptr;
		if (s)
			out.emplace_back(s->getId(), st->coopGearOf(u));
	}
	for (int id : st->coopHiddenSoldiers())
		out.emplace_back(id, st->coopHiddenGearOf(id));
	return out;
}

// The gear of this player's soldiers on @a st: all of them, or those that changed since they were last sent.
std::vector<SoldierGear> ownGear(Game* game, InventoryState* st, bool changedOnly)
{
	std::vector<SoldierGear> out;
	for (BattleUnit* u : *st->coopBattle()->getUnits())
	{
		Soldier* s = u ? u->getGeoscapeSoldier() : nullptr;
		if (!s || !SharedEcon::ownsSoldier(game, s))
			continue;
		const std::string gear = st->coopGearOf(u);
		const auto it = g_sent.find(s->getId());
		if (changedOnly && it != g_sent.end() && it->second == gear)
			continue;
		out.emplace_back(s->getId(), gear);
	}
	return out;
}

Json::Value message(const char* state, const std::string& key)
{
	Json::Value m(Json::objectValue);
	m["state"] = state;
	m["key"] = key;
	m["seat"] = connectionTCP::localSeat();
	return m;
}

Json::Value listOf(const std::vector<SoldierGear>& soldiers)
{
	Json::Value list(Json::arrayValue);
	for (const SoldierGear& s : soldiers)
	{
		Json::Value e(Json::objectValue);
		e["id"] = s.first;
		e["gear"] = s.second;
		list.append(e);
	}
	return list;
}

void announce(Game* game, bool reply)
{
	Json::Value m = message("base_inv_open", g_sentKey);
	m["reply"] = reply;
	game->getCoopMod()->sendTCPPacketData(m.toStyledString());
}

// Not the leader: own soldiers to the leader. @a full asks for every soldier's gear.
void sendRec(Game* game, const std::string& key, bool full, const std::vector<SoldierGear>& soldiers)
{
	Json::Value m = message("base_inv_rec", key);
	m["to"] = g_leader;
	m["seq"] = ++g_seq;
	m["full"] = full;
	m["units"] = listOf(soldiers);
	for (const SoldierGear& s : soldiers)
	{
		g_unitSeq[s.first] = g_seq;
		g_sent[s.first] = s.second;
	}
	if (full)
		g_fullAsked = true;
	game->getCoopMod()->sendTCPPacketData(m.toStyledString());
}

// The leader: the recs of the others, all in one rebuild (this machine's lifted item is kept). A soldier that comes out
// different goes back to its player on the next pass.
void applyRecs(Game* game, InventoryState* st, const std::vector<Json::Value>& recs)
{
	std::vector<SoldierGear> wanted;
	for (const Json::Value& rec : recs)
	{
		const int seat = rec.get("seat", -1).asInt();
		for (const Json::Value& u : rec["units"])
		{
			const int id = u.get("id", -1).asInt();
			const std::string gear = u.get("gear", "").asString();
			BattleUnit* unit = unitOf(st, id);
			const Soldier* s = unit ? unit->getGeoscapeSoldier() : hiddenSoldier(game, st, id);
			if (!s || s->getOwnerPlayerId() != seat)
				continue; // the sender's own soldiers only
			const auto before = std::find_if(wanted.begin(), wanted.end(), [id](const SoldierGear& w) { return w.first == id; });
			if (before != wanted.end())
				before->second = gear; // a newer rec of the same player
			else
				wanted.emplace_back(id, gear);
		}
		g_acks[seat] = rec.get("seq", 0).asInt();
		if (rec.get("full", false).asBool())
			g_fullDue = true;
	}
	std::vector<std::pair<BattleUnit*, std::string> > shown;
	std::vector<SoldierGear> hidden;
	for (const SoldierGear& w : wanted)
	{
		BattleUnit* unit = unitOf(st, w.first);
		if (!unit && st->coopHiddenGearOf(w.first) != w.second)
			hidden.push_back(w);
		else if (unit && st->coopGearOf(unit) != w.second)
			shown.emplace_back(unit, w.second);
	}
	if (shown.empty() && hidden.empty())
		return;
	st->coopAdoptGear(shown, true, hidden);
	for (const SoldierGear& w : wanted)
	{
		BattleUnit* unit = unitOf(st, w.first);
		if ((unit ? st->coopGearOf(unit) : st->coopHiddenGearOf(w.first)) == w.second)
			continue;
		g_force.insert(w.first);
		Log(LOG_INFO) << "[coop-equip] base: " << (unit ? "" : "hidden ") << "soldier " << w.first
			<< "'s gear from its player did not fit this pile; this machine's goes back";
	}
}

// Not the leader: the leader's gear. An own soldier is rebuilt only once the leader has answered the last rec that carried
// it. A rebuild that comes out short asks for every soldier.
void applyState(Game* game, InventoryState* st, const std::string& key, const Json::Value& msg)
{
	const int ack = msg["acks"].get(std::to_string(connectionTCP::localSeat()), 0).asInt();
	const bool full = msg.get("full", false).asBool();
	std::vector<std::pair<BattleUnit*, std::string> > shown;
	std::vector<SoldierGear> hidden;
	for (const Json::Value& u : msg["units"])
	{
		const int id = u.get("id", -1).asInt();
		const std::string gear = u.get("gear", "").asString();
		BattleUnit* unit = unitOf(st, id);
		const Soldier* s = unit ? unit->getGeoscapeSoldier() : nullptr;
		if (!s)
		{
			if (st->coopHidesSoldier(id) && st->coopHiddenGearOf(id) != gear)
				hidden.emplace_back(id, gear);
			continue;
		}
		const bool own = SharedEcon::ownsSoldier(game, s);
		const auto seq = g_unitSeq.find(id);
		if (own && seq != g_unitSeq.end() && ack < seq->second)
			continue; // a newer change of ours is on its way
		if (st->coopGearOf(unit) != gear)
			shown.emplace_back(unit, gear);
		else if (own)
			g_sent[id] = gear;
	}
	int shortfalls = 0;
	if (!shown.empty() || !hidden.empty())
	{
		st->coopAdoptGear(shown, false, hidden);
		for (const SoldierGear& h : hidden)
			if (st->coopHiddenGearOf(h.first) != h.second)
				++shortfalls;
		for (const auto& e : shown)
		{
			const Soldier* s = e.first->getGeoscapeSoldier();
			const std::string now = st->coopGearOf(e.first);
			if (SharedEcon::ownsSoldier(game, s))
				g_sent[s->getId()] = now;
			if (now != e.second)
				++shortfalls;
		}
	}
	if (full)
	{
		g_fullAsked = false;
		g_fullTries = shortfalls ? g_fullTries + 1 : 0;
	}
	if (shortfalls)
	{
		Log(LOG_INFO) << "[coop-equip] base: the gear of " << shortfalls << " soldier(s) from the leader did not fit this pile"
			<< (full ? " (full)" : "");
		if (!g_fullAsked && g_fullTries < FULL_TRIES_MAX)
			sendRec(game, key, true, std::vector<SoldierGear>());
	}
}

// The leader: every soldier whose gear changed since it was last sent, or everybody when a rec asked, with the answers.
void leaderPass(Game* game, InventoryState* st, const std::string& key)
{
	std::vector<SoldierGear> changed;
	for (const SoldierGear& s : allGear(st))
	{
		const auto it = g_sent.find(s.first);
		if (!g_fullDue && !g_force.count(s.first) && it != g_sent.end() && it->second == s.second)
			continue;
		g_sent[s.first] = s.second;
		changed.push_back(s);
	}
	if (changed.empty() && g_acks == g_acksSent && !g_fullDue)
		return;
	Json::Value m = message("base_inv_state", key);
	m["acks"] = Json::Value(Json::objectValue);
	for (const auto& ack : g_acks)
		m["acks"][std::to_string(ack.first)] = ack.second;
	m["full"] = g_fullDue;
	m["units"] = listOf(changed);
	game->getCoopMod()->sendTCPPacketData(m.toStyledString());
	g_acksSent = g_acks;
	g_fullDue = false;
	g_force.clear();
}

// The other players whose screen shows the pile @a key.
std::set<int> viewers(const std::string& key)
{
	std::set<int> seats;
	for (const auto& k : g_keys)
		if (!key.empty() && k.second == key && k.first != connectionTCP::localSeat())
			seats.insert(k.first);
	return seats;
}

void newLeader(Game* game, InventoryState* st, const std::string& key, int leader, const std::set<int>& others)
{
	g_leader = leader;
	g_sent.clear();
	g_unitSeq.clear();
	g_force.clear(); // the inbox stays: a first rec can arrive with the message that starts this
	g_acks.clear();
	g_acksSent.clear();
	g_recs.clear();
	g_awaited.clear();
	g_fullTries = 0;
	g_fullDue = g_fullAsked = false;
	if (leader < 0)
	{
		Log(LOG_INFO) << "[coop-equip] base: live gear ends";
		return;
	}
	Log(LOG_INFO) << "[coop-equip] base: live gear on pile " << key << ", seat " << leader << " leads";
	if (leader == connectionTCP::localSeat())
	{
		g_awaited = others;
		g_leadsSince = SDL_GetTicks();
		for (const SoldierGear& s : allGear(st))
			g_sent[s.first] = s.second; // the first rec of each player asks for every soldier
	}
	else
	{
		sendRec(game, key, true, ownGear(game, st, false));
	}
}

}

void onMessage(Game* game, const std::string& state, const Json::Value& msg)
{
	const int seat = msg.get("seat", -1).asInt();
	if (!game || !game->getCoopMod() || seat < 0 || seat == connectionTCP::localSeat())
		return;
	if (state == "base_inv_open")
	{
		g_keys[seat] = msg.get("key", "").asString();
		if (!msg.get("reply", false).asBool())
			announce(game, true);
	}
	else if (g_inbox.size() < INBOX_MAX)
	{
		g_inbox.push_back(msg);
	}
}

void pump(Game* game)
{
	if (!game || !game->getCoopMod())
		return;
	InventoryState* st = openScreen(game);
	// a soldier's armor was changed while the screen was open: the shown soldier is loaded again once nothing is lifted
	if (st && st == game->getStates().back() && st->coopArmorStale())
	{
		Inventory* inv = coopEquipInventoryOf(st);
		if (inv && !inv->getSelectedItem())
			st->init();
	}
	const bool link = connectionTCP::getCoopStatic();
	const std::string key = st && link && (connectionTCP::isSharedCampaignStatic() || connectionTCP::isSeparateCampaignStatic())
		&& !coopEquipOpen()
		? coopBaseScreenKey() : std::string();
	if (!link)
		g_keys.clear();
	for (auto it = g_keys.begin(); it != g_keys.end();)
	{
		if (CoopPlayers::player(it->first).connected())
			++it;
		else
			it = g_keys.erase(it);
	}
	if (key != g_sentKey)
	{
		g_sentKey = key;
		if (link)
			announce(game, false);
	}
	const int me = connectionTCP::localSeat();
	const std::set<int> others = viewers(key);
	const int leader = others.empty() ? -1 : std::min(me, *others.begin());
	if (leader != g_leader)
		newLeader(game, st, key, leader, others);
	if (leader < 0)
	{
		g_inbox.clear();
		return;
	}
	bool answer = false;
	std::vector<Json::Value> inbox;
	inbox.swap(g_inbox);
	for (const Json::Value& msg : inbox)
	{
		if (msg.get("key", "").asString() != key)
			continue;
		const int seat = msg.get("seat", -1).asInt();
		const bool rec = msg.get("state", "").asString() == "base_inv_rec";
		if (rec && leader == me && msg.get("to", 0).asInt() == me)
		{
			g_recs.push_back(msg);
			g_awaited.erase(seat);
		}
		else if (!rec && seat == leader)
		{
			applyState(game, st, key, msg);
		}
	}
	const Uint32 now = SDL_GetTicks();
	if (!g_recs.empty())
	{
		for (auto it = g_awaited.begin(); it != g_awaited.end();)
			it = others.count(*it) ? std::next(it) : g_awaited.erase(it);
		if (g_awaited.empty() || now - g_leadsSince >= AWAIT_MS)
		{
			applyRecs(game, st, g_recs);
			g_recs.clear();
			answer = true;
		}
	}
	if (!answer && now - g_lastPass < PASS_MS)
		return;
	g_lastPass = now;
	if (leader == me)
	{
		leaderPass(game, st, key);
	}
	else
	{
		const std::vector<SoldierGear> changed = ownGear(game, st, true);
		if (!changed.empty())
			sendRec(game, key, false, changed);
	}
}

}

}
