#include "SeparateEcon.h"

#include "connectionTCP.h"
#include "SharedEcon.h"
#include "CoopNet.h"
#include "CoopPlayers.h"
#include "CoopSide.h"
#include "CraftSeats.h"
#include "CoopState.h"
#include "../Engine/Game.h"
#include "../Engine/Language.h"
#include "../Engine/Logger.h"
#include "../Engine/State.h"
#include "../Geoscape/ConfirmLandingState.h"
#include "../Geoscape/GeoscapeState.h"
#include "../Geoscape/GeoscapeEventState.h"
#include "../Geoscape/ConfirmCydoniaState.h"
#include "../Geoscape/CraftErrorState.h"
#include "../Geoscape/BaseDefenseState.h"
#include "../Savegame/Base.h"
#include "../Savegame/BaseFacility.h"
#include "../Savegame/Craft.h"
#include "../Savegame/EquipmentLayoutItem.h"
#include "../Savegame/ItemContainer.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Soldier.h"
#include "../Savegame/Transfer.h"
#include "../Savegame/Ufo.h"
#include "../Savegame/Vehicle.h"
#include "../Savegame/AlienMission.h"
#include "../Savegame/AlienBase.h"
#include "../Savegame/MissionSite.h"
#include "../Mod/RuleBaseFacility.h"
#include "../Mod/RuleCraft.h"
#include "../Mod/RuleEvent.h"
#include "../Mod/RuleResearch.h"
#include "../Mod/AlienDeployment.h"
#include "../Mod/RuleItem.h"
#include "../Mod/RuleInventory.h"
#include "../Mod/Unit.h"
#include "../Mod/Mod.h"
#include "../Mod/Armor.h"

#include <algorithm>
#include <map>
#include <set>
#include <sstream>

namespace OpenXcom
{
// coop: closes the geoscape windows that hold an object (connectionTCP.cpp)
bool coopCloseMirrorHolders(Game* game, const std::vector<Target*>& doomed);

namespace SeparateEcon
{
namespace
{
int findBaseIndex(Game* game, const Base* base)
{
	if (!game || !game->getSavedGame() || !base) return -1;
	auto* bases = game->getSavedGame()->getBases();
	for (size_t i = 0; i < bases->size(); ++i)
		if (bases->at(i) == base) return static_cast<int>(i);
	return -1;
}

GeoscapeState* geo(Game* game)
{
	if (!game) return nullptr;
	for (State* state : game->getStates())
		if (GeoscapeState* gs = dynamic_cast<GeoscapeState*>(state)) return gs;
	return nullptr;
}

// The X-COM player's machine where the host plays the aliens on one world: a refusal of its battle request that waits
// for the "Waiting for" box to close, the reason it shows, and the landing answer whose refusal closes the box.
bool g_xcomRefused = false;
std::string g_xcomRefusedMessage;
int g_xcomLandReplySeq = 0;

// The base defence all players of a PvP campaign on one world see: the world it belongs to, the window's view and the
// host's result, this machine's window, and on the host the base, the UFO and which players pressed OK.
struct BaseDefenseRecord
{
	SavedGame* save = nullptr;
	BaseDefenseView view;
	BaseDefenseState* window = nullptr;
	Base* base = nullptr;
	Ufo* ufo = nullptr;
	bool hostOk = false, start = false, resend = false;
	CoopSeatSet clientsOk;

	// Every client pressed OK. The game waits for a player who is not here.
	bool allClientsOk() const { return clientsOk.hasAll(CoopPlayers::clients()); }
};
BaseDefenseRecord g_baseDefense;

// A player left while the window waits for somebody's OK, and the others stay: the window goes out again after the return.
void baseDefensePlayerLeft(const CoopPlayerEvent& event)
{
	if (event.kind == CoopPlayerEvent::Left && g_baseDefense.save && !g_baseDefense.allClientsOk())
		g_baseDefense.resend = true;
}
const bool g_baseDefenseHears = (CoopPlayers::listen(baseDefensePlayerLeft), true);

// The host's base defence of attack @a attack is open in the loaded world.
bool recordOpen(Game* game, int attack)
{
	return game && g_baseDefense.save && g_baseDefense.save == game->getSavedGame() && g_baseDefense.view.attack == attack;
}

// A base-defence message: the attack and the host's result, plus the window when @a window.
Json::Value baseDefenseMessage(const char* state, const BaseDefenseView& view, bool window)
{
	Json::Value msg;
	msg["state"] = state;
	msg["attack"] = view.attack;
	if (window)
	{
		msg["base"] = view.baseName;
		msg["ufo"] = view.ufoType;
		msg["race"] = view.race;
		msg["mission"] = view.mission;
		msg["extra"] = view.extraInfo;
		Json::Value defenses(Json::arrayValue);
		for (const std::string& type : view.defenseTypes)
			defenses.append(type);
		msg["defenses"] = defenses;
		msg["grav"] = view.gravShields;
		msg["xcomSeat"] = view.xcomSeat;
	}
	msg["rolled"] = view.rolled;
	msg["skipped"] = view.skipped;
	msg["destroyed"] = view.destroyed;
	Json::Value shots(Json::arrayValue);
	for (const BaseDefenseShot& shot : view.shots)
	{
		Json::Value one(Json::arrayValue);
		one.append(shot.result);
		one.append(shot.shieldDown);
		shots.append(one);
	}
	msg["shots"] = shots;
	msg["damage"] = view.ufoDamage;
	msg["shield"] = view.ufoShield;
	msg["status"] = view.ufoStatus;
	return msg;
}

// The host's result in a base-defence message.
void readBaseDefenseResult(const Json::Value& obj, BaseDefenseView& view)
{
	view.rolled = obj.get("rolled", false).asBool();
	view.skipped = obj.get("skipped", false).asBool();
	view.destroyed = obj.get("destroyed", false).asBool();
	view.shots.clear();
	for (const Json::Value& one : obj["shots"])
	{
		if (!one.isArray() || one.size() < 2)
			continue;
		BaseDefenseShot shot = { one[0u].asInt(), one[1u].asBool() };
		view.shots.push_back(shot);
	}
	view.ufoDamage = obj.get("damage", 0).asInt();
	view.ufoShield = obj.get("shield", 0).asInt();
	view.ufoStatus = obj.get("status", 0).asInt();
}

// The window and the host's result in a base_defense_open message.
BaseDefenseView readBaseDefenseWindow(const Json::Value& obj)
{
	BaseDefenseView view;
	view.attack = obj.get("attack", 0).asInt();
	view.baseName = obj.get("base", "").asString();
	view.ufoType = obj.get("ufo", "").asString();
	view.race = obj.get("race", "").asString();
	view.mission = obj.get("mission", "").asString();
	view.extraInfo = obj.get("extra", false).asBool();
	for (const Json::Value& type : obj["defenses"])
		view.defenseTypes.push_back(type.asString());
	view.gravShields = obj.get("grav", 0).asInt();
	view.xcomSeat = obj.get("xcomSeat", 0).asInt();
	readBaseDefenseResult(obj, view);
	return view;
}
}

Craft* resolveCraft(Game* game, const Json::Value& obj)
{
	if (!game || !game->getSavedGame()) return nullptr;
	// The base by its index and key: a base_move can land between the sender
	// building the message and this machine reading it.
	Base* base = SharedEcon::resolveBaseReference(game, obj.get("baseId", -1).asInt(),
		obj.get("baseKey", 0).asInt());
	if (!base) return nullptr;
	int id = obj.get("craftId", -1).asInt();
	std::string type = obj.get("craftType", "").asString();
	for (Craft* craft : *base->getCrafts())
		if (craft->getId() == id && craft->getRules()->getType() == type) return craft;
	return nullptr;
}

Json::Value craftMessage(const char* state, Game* game, Craft* craft)
{
	Json::Value msg;
	msg["state"] = state;
	msg["baseId"] = findBaseIndex(game, craft ? craft->getBase() : nullptr);
	msg["baseKey"] = craft && craft->getBase() ? craft->getBase()->_coop_base_id : 0;
	msg["craftId"] = craft ? craft->getId() : -1;
	msg["craftType"] = craft ? craft->getRules()->getType() : "";
	return msg;
}

namespace
{
int seatForPlayerName(const std::string& playerName)
{
	if (playerName.empty()) return -1;
	for (int seat = 0; seat < connectionTCP::seatCount(); ++seat)
	{
		const std::string name = connectionTCP::seatName(seat);
		if (name == playerName) return seat;
	}
	return -1;
}

void reconcileVehicleOwners(const Base* base, const std::vector<Vehicle*>& vehicles)
{
	if (!base) return;
	const std::string baseOwner = base->getOwnerPlayerName();
	for (Vehicle* vehicle : vehicles)
	{
		if (!vehicle) continue;
		if (vehicle->getOwnerPlayerName().empty())
		{
			// Vehicles from saves predating named ownership belong to the base
			// owner, and so do those a base defence takes out of the stores.
			// This is stable across reconnects, unlike the old seat value.
			const std::string legacyOwner = !baseOwner.empty()
				? baseOwner : connectionTCP::seatName(vehicle->getCoop());
			vehicle->setOwnerPlayerName(legacyOwner);
		}
		const int seat = seatForPlayerName(vehicle->getOwnerPlayerName());
		if (seat >= 0) vehicle->setCoop(seat);
	}
}

void reconcileVehicleOwners(Craft* craft)
{
	if (craft) reconcileVehicleOwners(craft->getBase(), *craft->getVehicles());
}
}

void synchronizeVehicleOwners(Game* game)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || !save->isSeparateSingleWorld())
	{
		return;
	}
	for (Base* base : *save->getBases())
		if (base)
		{
			for (Craft* craft : *base->getCrafts())
				reconcileVehicleOwners(craft);
			// a base under attack: also the tanks from its stores
			reconcileVehicleOwners(base, *base->getVehicles());
		}
}

void trimInitialCraftCrews(Game* game)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || !save->isSeparateCoopCampaign()
		|| save->getMonthsPassed() != -1)
	{
		return;
	}
	for (Base* base : *save->getBases())
	{
		if (!base || base->getOwnerPlayerName().empty()) continue;
		const int ownerSeat = seatForPlayerName(base->getOwnerPlayerName());
		if (ownerSeat < 0) continue;
		for (Craft* craft : *base->getCrafts())
		{
			if (!craft || craft->getMaxUnitsClamped() <= 0) continue;
			const int quota = CraftSeats::share(craft->getMaxUnitsClamped(),
				CraftSeats::sharers(), ownerSeat, ownerSeat);
			int used = craft->getSpaceUsedByOwner(ownerSeat);
			if (used <= quota) continue;
			for (auto it = base->getSoldiers()->rbegin();
				it != base->getSoldiers()->rend() && used > quota; ++it)
			{
				Soldier* soldier = *it;
				if (!soldier || soldier->getCraft() != craft
					|| soldier->getOwnerPlayerId() != ownerSeat)
				{
					continue;
				}
				used -= soldier->getArmor()->getTotalSize();
				soldier->setCraft(nullptr);
			}
			craft->resetCustomDeployment();
		}
	}
}

int normalizeSoldierIds(Game* game)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || !save->isSeparateSingleWorld())
	{
		return 0;
	}

	// Imported Separate bases used to retain their player-local Soldier ids.
	// Reserve every original id first so a replacement can never collide with a
	// later base whose roster has not been visited yet. Fill the lowest free id
	// instead of max+1 so player units always remain below MAX_SOLDIER_ID even in
	// long-running or heavily modded campaigns.
	int nextId = 1;
	std::set<int> reserved;
	// Soldiers in transit are live soldiers too: a transfer can still hold a
	// player-local id from an imported world.
	auto livingSoldiers = [](Base* base)
	{
		std::vector<Soldier*> soldiers(base->getSoldiers()->begin(), base->getSoldiers()->end());
		for (Transfer* transfer : *base->getTransfers())
			if (transfer && transfer->getSoldier())
				soldiers.push_back(transfer->getSoldier());
		return soldiers;
	};
	for (Base* base : *save->getBases())
	{
		if (!base) continue;
		for (Soldier* soldier : livingSoldiers(base))
			if (soldier) reserved.insert(soldier->getId());
	}
	for (Soldier* soldier : *save->getDeadSoldiers())
		if (soldier) reserved.insert(soldier->getId());

	std::set<int> used;
	int changed = 0;
	for (Base* base : *save->getBases())
	{
		if (!base) continue;
		for (Soldier* soldier : livingSoldiers(base))
		{
			if (!soldier) continue;
			const int oldId = soldier->getId();
			if (used.insert(oldId).second) continue;

			while (reserved.count(nextId)) ++nextId;
			const int newId = nextId++;
			if (Craft* craft = soldier->getCraft())
				craft->remapPilotId(oldId, newId);
			soldier->setId(newId);
			used.insert(newId);
			reserved.insert(newId);
			++changed;
			Log(LOG_INFO) << "Separate Campaign: upgraded duplicate soldier id "
				<< oldId << " -> " << newId << " for " << soldier->getName();
		}
	}

	// New hires use SavedGame's STR_SOLDIER counter. Keep it beyond every
	// migrated/live/dead id or the next purchase could recreate the collision.
	int highestId = 0;
	for (int id : reserved) highestId = std::max(highestId, id);
	std::map<std::string, int> ids = save->getAllIds();
	if (ids["STR_SOLDIER"] <= highestId)
	{
		ids["STR_SOLDIER"] = highestId + 1;
		save->setAllIds(ids);
	}

	return changed;
}

int normalizeCraftIds(Game* game)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || !save->isSeparateSingleWorld() || save->getSavedBattle())
	{
		return 0;
	}
	// The host owns every id. A replica adopts the host's already-unique world
	// and must never renumber a craft on its own.
	if (game->getCoopMod() && game->getCoopMod()->isCampaignReplica())
	{
		return 0;
	}

	// Vanilla gives every craft an id that is unique per craft type across the
	// whole world, and saves name a craft by that (type, id) pair: craft and UFO
	// destinations, escorts, interception orders, harness commands. Each player's
	// starting base was built in its own new-game world with its own id counters,
	// so the merged world held SKYRANGER-1 at two bases. The first base in world
	// order keeps its ids; a later duplicate takes the next free id of its type.
	// In-memory references (soldier seats, destinations) are pointers and follow
	// the craft. A craft in transit is a live craft too.
	auto livingCrafts = [](Base* base)
	{
		std::vector<Craft*> crafts(base->getCrafts()->begin(), base->getCrafts()->end());
		for (Transfer* transfer : *base->getTransfers())
			if (transfer && transfer->getCraft())
				crafts.push_back(transfer->getCraft());
		return crafts;
	};

	std::map<std::string, int> highest;
	for (Base* base : *save->getBases())
	{
		if (!base) continue;
		for (Craft* craft : livingCrafts(base))
			if (craft)
			{
				int& top = highest[craft->getRules()->getType()];
				top = std::max(top, craft->getId());
			}
	}

	// Raise each type's counter past every live id first, so a renumbered craft
	// and every later purchase or production get a fresh id.
	std::map<std::string, int> ids = save->getAllIds();
	bool raised = false;
	for (const auto& top : highest)
	{
		if (ids[top.first] <= top.second)
		{
			ids[top.first] = top.second + 1;
			raised = true;
		}
	}
	if (raised)
	{
		save->setAllIds(ids);
	}

	std::set<std::pair<std::string, int>> used;
	int changed = 0;
	for (Base* base : *save->getBases())
	{
		if (!base) continue;
		for (Craft* craft : livingCrafts(base))
		{
			if (!craft) continue;
			const std::string& type = craft->getRules()->getType();
			const int oldId = craft->getId();
			if (used.insert(std::make_pair(type, oldId)).second) continue;

			const int newId = save->getId(type);
			craft->setId(newId);
			used.insert(std::make_pair(type, newId));
			++changed;
			Log(LOG_INFO) << "Separate Campaign: duplicate craft id " << type << "-" << oldId
				<< " at " << base->getName() << " -> " << type << "-" << newId;
		}
	}
	return changed;
}

int playerMaintenance(Game* game, const std::string& playerName)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || !game->getCoopMod() || !game->getCoopMod()->isSeparateEconomy())
		return save ? save->getBaseMaintenance() : 0;

	int total = 0;
	for (Base* base : *save->getBases())
	{
		if (!base) continue;
		// An ownerless (legacy) base is the host's: billed once.
		const bool billed = base->getOwnerPlayerName().empty()
			? !save->economyPlayers().empty() && playerName == save->economyPlayers().front()
			: base->isOwnedByPlayer(playerName);
		if (!playerName.empty() && billed)
		{
			total += base->getMonthlyMaintenace();
		}
	}
	return total;
}

int localPlayerMaintenance(Game* game)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || !game->getCoopMod() || !game->getCoopMod()->isSeparateEconomy())
		return save ? save->getBaseMaintenance() : 0;
	// coop: an alien player sees X-COM as a whole, the upkeep of all bases
	if (save->pvpOneWorldAlienHere())
		return save->getBaseMaintenance();

	const std::string playerName = connectionTCP::seatName(connectionTCP::localSeat());
	int total = playerMaintenance(game, playerName);
	// Ownerless bases only exist in legacy saves before their ownership upgrade.
	for (Base* base : *save->getBases())
		if (base && base->getOwnerPlayerName().empty() && !base->_isForeignBase)
			total += base->getMonthlyMaintenace();
	return total;
}

namespace
{

/// What this client read last about the first bases, and in which session.
std::vector<std::string> g_firstBasesMissing;
std::uint32_t g_firstBasesSession = 0;

}

bool onMessage(Game* game, const std::string& state, const Json::Value& obj)
{
	if (state == "separate_ufopedia_status")
	{
		if (game && game->getCoopMod() && game->getCoopMod()->getServerOwner()
			&& game->getSavedGame())
		{
			const std::string rule = obj.get("rule", "").asString();
			const int status = obj.get("status", 0).asInt();
			const std::string player = CoopPlayers::name(CoopNet::sender());
			if (!player.empty() && !rule.empty() && status >= 0 && status <= 2)
				game->getSavedGame()->getSeparateCampaign().setUfopediaRuleStatus(
					player, rule, status);
		}
		return true;
	}
	if (state == "first_bases")
	{
		g_firstBasesMissing.clear();
		for (const Json::Value& name : obj["missing"])
			g_firstBasesMissing.push_back(name.asString());
		g_firstBasesSession = CoopPlayers::sessionNumber();
		return true;
	}
	if (state == "separate_geoscape_event")
	{
		if (game && game->getCoopMod() && !game->getCoopMod()->getServerOwner()
			&& game->getSavedGame() && game->getMod())
		{
			// The world stream replaces SavedGame, while this option lives in the
			// multiplayer session.  Keep both policy sources aligned before applying
			// an event so live play behaves exactly like the same save after reload.
			if (game->getSavedGame()->getSeparateCampaign().isResearchSharingEnabled()
				!= game->getCoopMod()->_enable_research_sync)
			{
				game->getSavedGame()->setSeparateResearchSharingEnabled(
					game->getCoopMod()->_enable_research_sync, game->getMod());
			}
			// The host already executed eventLogic and resolved any random research.
			// Adopt its canonical Shared Research list before constructing the event
			// state, so the replica cannot select a different event reward.
			const std::string eventOwner = obj.get("ownerPlayerName", "").asString(); // whose window it is
			const std::string owner = obj.get("researchPlayer", eventOwner).asString(); // whose research the topics go to
			Base* researchBase = nullptr;
			for (Base* candidate : *game->getSavedGame()->getBases())
				if (candidate && (owner.empty()
					? !candidate->_isForeignBase : candidate->isOwnedByPlayer(owner)))
				{
					researchBase = candidate;
					break;
				}
			if (!researchBase && !game->getSavedGame()->getBases()->empty())
				researchBase = game->getSavedGame()->getBases()->front();

			std::string adoptedArticle;
			const size_t diaryBefore = game->getSavedGame()->getResearchDiary().size();
			const Json::Value& discovered = obj["discoveredResearch"];
			for (Json::ArrayIndex i = 0; i < discovered.size(); ++i)
			{
				const std::string name = discovered[i].asString();
				if (!game->getSavedGame()->isResearchedByName(name, false))
					if (RuleResearch* rule = game->getMod()->getResearch(name, false))
					{
						adoptedArticle = !rule->getLookup()
							? rule->getName() : rule->getLookup()->getName();
						game->getSavedGame()->addFinishedResearch(
							rule, game->getMod(), researchBase, true);
					}
			}
			// Private research: the host gave the event's topics to the owner's
			// profile, so adopt that profile's new topics at the owner's base.
			const Json::Value& ownerResearch = obj["ownerResearch"];
			if (!owner.empty() && researchBase && researchBase->isOwnedByPlayer(owner))
				for (Json::ArrayIndex i = 0; i < ownerResearch.size(); ++i)
				{
					const std::string name = ownerResearch[i].asString();
					if (!game->getSavedGame()->isResearchedForPlayer(name, owner, false))
						if (RuleResearch* rule = game->getMod()->getResearch(name, false))
						{
							adoptedArticle = !rule->getLookup()
								? rule->getName() : rule->getLookup()->getName();
							game->getSavedGame()->addFinishedResearch(
								rule, game->getMod(), researchBase, true);
						}
				}
			SharedEcon::adoptDiaryEntries(game, diaryBefore, obj["diary"]);
			// The research side effects of these topics (obsolete projects, spawned
			// items and events, custom counters such as XCOM Files' Secret Files
			// unlocks) ran on the host and arrive as its results: research_effects and
			// world_extras. Re-running them here would roll this replica's own RNG
			// for a spawned event's countdown.
			// The event's own rewards at its owner's bases (items, crafts, persons).
			SharedEcon::applyEventRewards(game, obj["rewards"]);
			const Json::Value& playerFunds = obj["playerFunds"];
			if (playerFunds.isObject())
				for (const std::string& playerName : playerFunds.getMemberNames())
				{
					SeparateFundsScope wallet(game->getSavedGame(), playerName);
					game->getSavedGame()->setFundsRaw(playerFunds[playerName].asInt64());
				}
			if (RuleEvent* eventRule = game->getMod()->getEvent(
				obj.get("event", "").asString(), false))
				if (GeoscapeState* gs = geo(game))
				{
					// The replica only shows the host's result. Constructing the
					// window must not run eventLogic here: that would apply funds,
					// transfers, mission rolls and RNG to the replica a second time.
					if ((eventOwner.empty() || eventOwner == connectionTCP::seatName(connectionTCP::localSeat())) && showsHostNotices(game))
					{
						GeoscapeEventDisplay display;
						display.place = obj.get("place", "").asString();
						const Json::Value& rows = obj["rows"];
						for (Json::ArrayIndex i = 0; i < rows.size(); ++i)
							if (rows[i].isArray() && rows[i].size() == 2)
								display.rows.push_back(std::make_pair(
									rows[i][0].asString(), rows[i][1].asString()));
						GeoscapeEventState* eventState = new GeoscapeEventState(
							*eventRule, eventOwner, false, &display);
						std::string article = obj.get("researchName", "").asString();
						if (article.empty()) article = adoptedArticle;
						eventState->setReplicatedResearchNames(
							article,
							obj.get("bonusResearchName", "").asString());
						gs->popup(eventState);
					}
				}
		}
		return true;
	}
	if (state == "separate_apply")
	{
		// ownerPlayerName is the persistent Separate authority; _isForeignBase is
		// only a local presentation/permission cache.  A streamed or resumed world
		// may have been loaded before this process knew its final seat, so refresh
		// that cache before SharedEcon applies a host result.  In particular this
		// prevents a host-owned research_done from opening a completion popup on the
		// client.  Returning false intentionally passes the packet to the generic
		// validated command engine after the Separate preparation step.
		if (game && game->getCoopMod())
			game->getCoopMod()->refreshSeparateBaseOwnership();
		return false;
	}
	if (state == "separate_mission_research")
	{
		if (game && game->getCoopMod() && !game->getCoopMod()->getServerOwner()
			&& game->getSavedGame() && game->getMod())
		{
			const RuleResearch* research = game->getMod()->getResearch(
				obj.get("research", "").asString(), false);
			const std::string bonusName = obj.get("bonus", "").asString();
			const RuleResearch* bonus = bonusName.empty()
				? nullptr : game->getMod()->getResearch(bonusName, false);
			const AlienDeployment* deployment = game->getMod()->getDeployment(
				obj.get("deployment", "").asString(), false);
			if (research && deployment)
				game->getSavedGame()->handleResearchUnlockedByMissions(research,
					game->getMod(), deployment, nullptr,
					obj.get("ownerPlayerName", "").asString(), &bonus);
		}
		return true;
	}
	if (state == "separate_battle_refused")
	{
		// coop: the host plays the aliens and started no battle for this X-COM player's request. The "Waiting for"
		// box closes itself once it is on top (a battle-download dialog above it closes itself first) and shows the
		// reason; with no box up the reason shows at once.
		if (game && game->getCoopMod() && !game->getCoopMod()->getServerOwner())
		{
			const std::string message = obj.get("message", "").asString();
			bool waiting = false;
			for (State* st : game->getStates())
				if (CoopState* cs = dynamic_cast<CoopState*>(st))
					waiting = waiting || cs->getStateCode() == 3;
			if (waiting)
			{
				g_xcomRefused = true;
				g_xcomRefusedMessage = message;
			}
			else if (!message.empty())
				game->pushState(new CraftErrorState(0, message));
			Log(LOG_INFO) << "[coop] client: the host started no battle";
		}
		return true;
	}
	if (state == "base_defense_open")
	{
		// coop: a PvP campaign on one world - the partner's copy of the host's base-defence window
		if (game && game->getCoopMod() && !game->getCoopMod()->getServerOwner() && game->getSavedGame() && game->getMod())
		{
			const int attack = obj.get("attack", 0).asInt();
			if (!(g_baseDefense.window && g_baseDefense.view.attack == attack))
			{
				g_baseDefense = BaseDefenseRecord();
				g_baseDefense.save = game->getSavedGame();
				g_baseDefense.view = readBaseDefenseWindow(obj);
				GeoscapeState* gs = geo(game);
				BaseDefenseState* window = new BaseDefenseState(gs, g_baseDefense.view);
				g_baseDefense.window = window;
				Log(LOG_INFO) << "[coop] base defence: window opened (chooser " << (window->coopChooser() ? 1 : 0) << ")";
				if (gs)
					gs->popup(window);
				else
					game->pushState(window);
			}
		}
		return true;
	}
	if (state == "base_defense_shots")
	{
		// coop: the host's shots (or the X-COM player's "Let them in...") reach the partner's window and its copy of the UFO
		if (game && game->getCoopMod() && !game->getCoopMod()->getServerOwner() && game->getSavedGame() && game->getMod())
		{
			const int attack = obj.get("attack", 0).asInt();
			if (g_baseDefense.save && g_baseDefense.view.attack == attack)
			{
				readBaseDefenseResult(obj, g_baseDefense.view);
				if (g_baseDefense.view.rolled)
				{
					for (Ufo* ufo : *game->getSavedGame()->getUfos())
					{
						if (ufo && ufo->getCoopUfoId() == attack)
						{
							const int status = g_baseDefense.view.ufoStatus;
							ufo->setDamage(g_baseDefense.view.ufoDamage, game->getMod());
							ufo->setShield(g_baseDefense.view.ufoShield);
							ufo->setStatusCoop(status >= (int)Ufo::FLYING && status <= (int)Ufo::IGNORE_ME
								? (Ufo::UfoStatus)status : Ufo::IGNORE_ME);
							break;
						}
					}
				}
				if (g_baseDefense.window)
					g_baseDefense.window->coopShots(g_baseDefense.view);
				Log(LOG_INFO) << "[coop] base defence: shots received (" << g_baseDefense.view.shots.size() << ")";
			}
		}
		return true;
	}
	if (state == "base_defense_choice")
	{
		// coop: the X-COM player pressed Fire! or "Let them in..." in the base-defence window
		if (game && game->getCoopMod() && game->getCoopMod()->getServerOwner() && game->getSavedGame())
		{
			const int attack = obj.get("attack", 0).asInt();
			if (game->getSavedGame()->pvpOneWorldAlienSeat(CoopNet::sender()))
			{
				Log(LOG_INFO) << "[coop] base defence: a choice from the alien player was ignored";
			}
			else if (recordOpen(game, attack) && CoopNet::sender() != g_baseDefense.view.xcomSeat)
			{
				Log(LOG_INFO) << "[coop] base defence: a choice of seat " << CoopNet::sender() << " was ignored, seat "
					<< g_baseDefense.view.xcomSeat << " chooses";
			}
			else if (recordOpen(game, attack) && g_baseDefense.window && !g_baseDefense.view.rolled
				&& !g_baseDefense.view.skipped)
			{
				if (obj.get("start", false).asBool())
				{
					Log(LOG_INFO) << "[coop] base defence: the partner chose start";
					g_baseDefense.window->coopRoll();
				}
				else
				{
					Log(LOG_INFO) << "[coop] base defence: the partner chose skip";
					g_baseDefense.window->coopSkipped();
					g_baseDefense.view.skipped = true;
					// the other alien players' windows get their OK too
					const Json::Value result = baseDefenseMessage("base_defense_shots", g_baseDefense.view, false);
					for (int seat : CoopPlayers::clients())
						if (seat != CoopNet::sender())
							CoopNet::sendTo(seat, result);
				}
			}
		}
		return true;
	}
	if (state == "base_defense_ok")
	{
		// coop: a player pressed OK on its base-defence window; once everybody has, the host's globe starts the battle
		if (game && game->getCoopMod() && game->getCoopMod()->getServerOwner() && game->getSavedGame())
		{
			const int attack = obj.get("attack", 0).asInt();
			if (recordOpen(game, attack) && !g_baseDefense.clientsOk.has(CoopNet::sender()))
			{
				g_baseDefense.clientsOk.add(CoopNet::sender());
				Log(LOG_INFO) << "[coop] base defence: the partner pressed OK (seat " << CoopNet::sender() << ")";
				if (g_baseDefense.hostOk && g_baseDefense.allClientsOk())
				{
					CoopState* box = game->getStates().empty() ? nullptr : dynamic_cast<CoopState*>(game->getStates().back());
					if (box && box->getStateCode() == 3)
						game->popState();
					g_baseDefense.start = true;
					Log(LOG_INFO) << "[coop] base defence: both players pressed OK";
				}
			}
		}
		return true;
	}
	if (state == "separate_cydonia_request")
	{
		// The alien player of a PvP campaign commands no X-COM craft: the host ignores its request.
		if (game && game->getSavedGame() && game->getCoopMod() && game->getCoopMod()->getServerOwner()
			&& game->getSavedGame()->pvpOneWorldAlienSeat(CoopNet::sender()))
		{
			Log(LOG_INFO) << "[coop] final mission request refused: sent by the alien player";
			return true;
		}
		if (game && game->getCoopMod() && game->getCoopMod()->getServerOwner())
		{
			Craft* craft = resolveCraft(game, obj);
			const int seat = CoopNet::sender();
			if (craft && seat >= 0 && !game->getSavedGame()->getSavedBattle() && game->getCoopMod()->finalMissionNeedsVote(seat))
			{
				game->getCoopMod()->askFinalMission(seat, craftMessage("final_mission", game, craft).toStyledString());
			}
			else if (game->getSavedGame() && game->getSavedGame()->pvpOneWorldAlienHere())
			{
				// coop: the host plays the aliens: the X-COM player's final mission starts while the alien player's
				// globe is on top (its own screens stop the world)
				GeoscapeState* gs = geo(game);
				if (craft && gs)
					gs->queueXcomBattleRequest(craft, true, true, false);
				else
					refuseXcomBattle(game, "");
			}
			else if (craft && !game->getSavedGame()->getSavedBattle())
			{
				ConfirmCydoniaState* confirm = new ConfirmCydoniaState(craft);
				game->pushState(confirm);
				confirm->btnYesClick(nullptr);
			}
		}
		return true;
	}
	return false;
}

void setUfopediaRuleStatus(Game* game, const std::string& rule, int status)
{
	if (!game || !game->getSavedGame() || rule.empty()) return;
	game->getSavedGame()->setUfopediaRuleStatus(rule, status);
	if (!game->getCoopMod() || !game->getCoopMod()->isSeparateEconomy()
		|| game->getCoopMod()->getServerOwner() || game->getSavedGame()->pvpOneWorldAlienHere())
		return;
	Json::Value msg;
	msg["state"] = "separate_ufopedia_status";
	msg["rule"] = rule;
	msg["status"] = status;
	game->getCoopMod()->sendTCPPacketData(msg.toStyledString());
}

int submitLocalCmd(Game* game, const std::string& cmd, int baseId,
	const Json::Value& payload)
{
	if (!game || !game->getCoopMod() || game->getCoopMod()->isSharedCampaign()) return 0;
	return SharedEcon::submitCommandEngine(game, cmd, baseId, payload, true);
}

int baseIndex(Game* game, const Base* base)
{
	return findBaseIndex(game, base);
}

bool ownsCraft(Game* game, const Craft* craft)
{
	if (!game || !craft || !craft->getBase()) return false;
	if (!game->getCoopMod() || !game->getCoopMod()->isSeparateCampaign()) return true;
	// _isForeignBase is the local-view ownership flag derived from the persistent
	// owner player name by refreshSeparateBaseOwnership(). During an incoming
	// packet the static seat roster can briefly be unavailable/stale even though
	// that derivation has already completed; re-reading seatName here caused the
	// rightful client to reject its landing prompt.
	return !craft->getBase()->_isForeignBase;
}

std::string missionTargetOwner(const Target* target)
{
	if (!target) return std::string();
	std::string owner;
	if (const Ufo* ufo = dynamic_cast<const Ufo*>(target))
	{
		if (ufo->getMission()) owner = ufo->getMission()->getOwnerPlayerName();
	}
	else if (const MissionSite* site = dynamic_cast<const MissionSite*>(target))
	{
		owner = site->getOwnerPlayerName();
	}
	else if (const AlienBase* base = dynamic_cast<const AlienBase*>(target))
	{
		owner = base->getOwnerPlayerName();
	}
	return owner;
}

bool showMissionTargetOwner(Game* game)
{
	return game && game->getSavedGame() && game->getCoopMod()
		&& game->getCoopMod()->isSeparateEconomy()
		&& game->getSavedGame()->getSeparateCampaign().haveDifferentFactions();
}

bool ownsMissionTarget(Game* game, const Target* target)
{
	return ownsMissionTarget(game, target, connectionTCP::localSeat());
}

bool ownsMissionTarget(Game* game, const Target* target, int seat)
{
	if (!game || !target || !game->getCoopMod()
		|| !game->getCoopMod()->isSeparateCampaign()) return true;
	// Ownership exists only to separate faction-restricted content. If every
	// player selected the same faction, old saves may still contain an owner on
	// a target, but that target is cooperative and must remain usable by both.
	if (!game->getSavedGame()
		|| !game->getSavedGame()->getSeparateCampaign().haveDifferentFactions())
		return true;
	const std::string owner = missionTargetOwner(target);
	if (owner.empty()) return true;
	return game->getSavedGame()->getSeparateCampaign().isSameFaction(owner, connectionTCP::seatName(seat));
}

bool showResearchCompletion(Game* game, const Base* base)
{
	if (!game || !base || !game->getCoopMod()
		|| !game->getCoopMod()->isSeparateCampaign())
		return true;
	// The multiplayer option is the campaign policy source. When research is
	// shared, a completed topic belongs to both player profiles and both players
	// receive the same completion dialog as Shared Campaign. In private mode the
	// host still simulates every base, but only that base's owner is notified.
	if (!showsHostNotices(game))
		return false;
	return game->getCoopMod()->_enable_research_sync || !base->_isForeignBase;
}

std::string baseWalletOwner(Game* game, const Base* base)
{
	if (!game || !base || !game->getCoopMod()
		|| !game->getCoopMod()->isSeparateEconomy())
		return std::string();
	return base->getOwnerPlayerName();
}

int baseOwnerSeat(Game* game, const Base* base)
{
	if (!game || !base || !game->getSavedGame() || !game->getCoopMod() || !game->getCoopMod()->isSeparateCampaign()
		|| base->getOwnerPlayerName().empty()) return -1;
	const std::vector<std::string>& players = game->getSavedGame()->getCoopPlayers();
	const auto seat = std::find(players.begin(), players.end(), base->getOwnerPlayerName());
	return seat == players.end() ? -1 : (int)(seat - players.begin());
}

std::vector<std::string> playersWithoutBase(const SavedGame* save)
{
	std::vector<std::string> names;
	if (!save) return names;
	const bool starts = save->getMonthsPassed() == -1;
	for (const std::string& name : save->getCoopPlayers())
	{
		if (name.empty() || CoopSide::playerPlaysAliens(save, name)) continue;
		bool owns = false;
		for (const Base* base : *save->getBases())
		{
			if (!base || !base->isOwnedByPlayer(name)) continue;
			// at the start the base of who still places it is there already, without a place or a name
			if (starts && (base->getName().empty() || (base->getLongitude() == 0 && base->getLatitude() == 0))) continue;
			owns = true;
			break;
		}
		if (!owns) names.push_back(name);
	}
	return names;
}

bool hostPlacesFirstBase(const SavedGame* save)
{
	if (!save || save->getMonthsPassed() != -1) return false;
	const std::vector<std::string> names = playersWithoutBase(save);
	return std::find(names.begin(), names.end(), CoopPlayers::name(0)) != names.end();
}

namespace
{

/// What the host sent last about the first bases, and to whom.
std::string g_firstBasesSent;
/// Who asked for the world while there was none to send.
CoopSeatSet g_askedTooEarly;

Json::Value firstBasesMessage(const SavedGame* save)
{
	Json::Value msg;
	msg["state"] = "first_bases";
	msg["missing"] = Json::Value(Json::arrayValue);
	for (const std::string& name : playersWithoutBase(save))
		msg["missing"].append(name);
	return msg;
}
}

bool worldWaitsForHostBase(Game* game, int seat)
{
	const SavedGame* save = game ? game->getSavedGame() : nullptr;
	const bool waits = save && game->getCoopMod()->isSeparateCampaign() && hostPlacesFirstBase(save);
	if (save && (waits || g_askedTooEarly.has(seat)))
		CoopNet::sendTo(seat, firstBasesMessage(save));
	if (waits && !g_askedTooEarly.has(seat))
		Log(LOG_INFO) << "[coop] seat " << seat << " asks for the world while the host places its first base: it waits";
	if (waits)
		g_askedTooEarly.add(seat);
	else
		g_askedTooEarly.remove(seat);
	return waits;
}

void sendFirstBases(Game* game)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	if (!save || save->getMonthsPassed() != -1 || save->getCoopPlayers().size() <= 2
		|| !game->getCoopMod()->getServerOwner() || !game->getCoopMod()->isSeparateCampaign())
	{
		g_firstBasesSent.clear();
		return;
	}
	const Json::Value msg = firstBasesMessage(save);
	// said again to a player who comes back
	std::string said = msg.toStyledString();
	for (int seat : CoopPlayers::connected())
		said += std::to_string(seat);
	if (said == g_firstBasesSent) return;
	g_firstBasesSent = said;
	CoopNet::sendAll(msg);
}

bool hostFirstBases(std::vector<std::string>& names)
{
	if (g_firstBasesSession == 0 || g_firstBasesSession != CoopPlayers::sessionNumber()) return false;
	names = g_firstBasesMissing;
	return true;
}

bool ownsBase(Game* game, const Base* base)
{
	if (!game || !base || !game->getCoopMod()
		|| !game->getCoopMod()->isSeparateCampaign())
		return true;
	const std::string localName = connectionTCP::seatName(connectionTCP::localSeat());
	const std::string ownerName = base->getOwnerPlayerName();
	// Current Separate saves always have a persistent name. Keep _isForeignBase
	// only as a safe fallback for an old save while it is being upgraded.
	return ownerName.empty() ? !base->_isForeignBase : ownerName == localName;
}

Base* noticeBase(Game* game, Base* base)
{
	if (ownsBase(game, base)) return base;
	Base* own = game->getSavedGame()->getCoopHqBase();
	return own && ownsBase(game, own) ? own : nullptr;
}

bool trainsAtBase(Game* game, Base* base)
{
	if (ownsBase(game, base)) return true;
	for (const Soldier* s : *base->getSoldiers())
		if (SharedEcon::ownsSoldier(game, s)) return true;
	return false;
}

bool showBaseNotification(Game* game, const Base* base)
{
	if (!game || !base || !game->getCoopMod()
		|| !game->getCoopMod()->isSeparateCampaign())
		return true;
	return showsHostNotices(game) && ownsBase(game, base);
}

bool showsHostNotices(Game* game)
{
	return !(game && game->getSavedGame() && game->getSavedGame()->pvpOneWorldAlienHere());
}

bool consumeSharedResearchItem(Game* game, Base* projectBase,
	const RuleResearch* research)
{
	if (!game || !projectBase || !research || !research->isHoldingNeededItem())
		return false;

	SavedGame* save = game->getSavedGame();
	if (!save) return false;

	if (game->getCoopMod() && game->getCoopMod()->isSeparateEconomy()
		&& game->getCoopMod()->_enable_research_sync)
	{
		// Shared Research lets an item in any base unlock the topic. Take it from
		// the project's own base first, then from the same player's other bases,
		// and only then from another player's base.
		const RuleItem* needed = research->getNeededItem();
		std::vector<Base*> sources{ projectBase };
		for (Base* source : *save->getBases())
			if (source != projectBase
				&& source->getOwnerPlayerName() == projectBase->getOwnerPlayerName())
				sources.push_back(source);
		for (Base* source : *save->getBases())
			if (std::find(sources.begin(), sources.end(), source) == sources.end())
				sources.push_back(source);
		for (Base* source : sources)
			if (source->getStorageItems()->getItem(needed) > 0)
			{
				source->getStorageItems()->removeItem(needed, 1);
				return true;
			}
		return false;
	}

	if (projectBase->getStorageItems()->getItem(research->getNeededItem()) > 0)
	{
		projectBase->getStorageItems()->removeItem(research->getNeededItem(), 1);
		return true;
	}
	return false;
}

bool refuseForeignCraftChange(Game* game, const Base* base)
{
	if (!game || !base || !base->_isForeignBase || !connectionTCP::isSeparateCampaignStatic()) return false;
	SharedEcon::showFail(game, "STR_COOP_NOT_YOUR_CRAFT");
	return true;
}

bool allowsForeignBaseCommand(const std::string& cmd, bool remote)
{
	// Player-facing exceptions agreed for a foreign Separate base. Commands in
	// the second group are host simulation results, never remote player requests.
	// A visitor may buy, equip/crew with their own soldiers and vehicles, and
	// sack, rename, re-armor, train, promote, re-flag, re-voice, give away or
	// change the look of their own soldier stationed there (the validators check
	// the soldier's owner; armor comes from that base's stores;
	// training uses that base's gym and psi lab), and equip their own
	// soldiers there from that base's stores (soldier_layout).
	// Everybody may change the order in which the soldiers of a base leave their
	// craft (soldier_order): it takes nothing from its owner.
	// Craft weapon rearm stays with the base owner.
	if (cmd == "buy" || cmd == "craft_equip" || cmd == "craft_assign"
		|| cmd == "sack" || cmd == "soldier_rename" || cmd == "soldier_armor"
		|| cmd == "soldier_training" || cmd == "soldier_layout"
		|| cmd == "soldier_rank" || cmd == "soldier_nationality" || cmd == "soldier_voice"
		|| cmd == "soldier_gift" || cmd == "soldier_look" || cmd == "soldier_order")
		return true;
	// A saved equipment template belongs to its player, not to a base: the
	// command names no base, and no base's owner may refuse it.
	if (cmd == "equipment_template")
		return true;
	return !remote && isHostSimulationResult(cmd);
}

bool allowsForeignBaseCommand(const std::string& cmd, bool remote,
	const Json::Value& payload, const Base* base, int seat)
{
	if (allowsForeignBaseCommand(cmd, remote)) return true;
	// As with armor, a visitor may transform their own soldier stationed
	// at another player's base. The validator checks the soldier's owner, the
	// cost comes from the visitor's wallet and the required items from that
	// base's stores. A dead soldier is not stationed there: it stays refused.
	if (cmd == "soldier_transform")
		return !payload.get("dead", false).asBool();
	// A visitor may transfer their own soldiers out of another player's
	// base. Every entry must be one of the requester's soldiers there: items,
	// crafts, staff and the partner's soldiers stay with the base owner.
	if (cmd != "transfer" || !base) return false;
	const Json::Value& soldiers = payload["soldiers"];
	if (!soldiers.isArray() || soldiers.empty()) return false;
	if (payload["crafts"].isArray() && !payload["crafts"].empty()) return false;
	if (payload.get("scientists", 0).asInt() > 0 || payload.get("engineers", 0).asInt() > 0)
		return false;
	if (payload["items"].isArray())
		for (const auto& item : payload["items"])
			if (item.get("qty", 0).asInt() > 0) return false;
	for (const auto& id : soldiers)
	{
		const Soldier* owned = nullptr;
		for (const Soldier* s : *const_cast<Base*>(base)->getSoldiers())
			if (s->getId() == id.asInt() && s->getOwnerPlayerId() == seat) { owned = s; break; }
		if (!owned) return false;
	}
	return true;
}

bool isHostSimulationResult(const std::string& cmd)
{
	return cmd == "research_done" || cmd == "research_effects" || cmd == "world_extras" || cmd == "month_scores"
		|| cmd == "fac_done" || cmd == "prod_done" || cmd == "prod_fx" || cmd == "transfer_arrived" || cmd == "base_upkeep" || cmd == "base_destroyed"
		|| cmd == "patrol_prompt" || cmd == "base_damaged"
		|| cmd == "alien_base_found" || cmd == "alien_bases" || cmd == "arc_research" || cmd == "alert" || cmd == "day_tick"
		|| cmd == "land_prompt" || cmd == "land_close" || cmd == "unassign_wounded" || cmd == "craft_lost"
		|| cmd == "soldier_fx";
}

bool validateCraftAssign(Game* game, const Json::Value& payload, Base* base,
	int seat, int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!game || !base) { failReason = "base not found"; return false; }
	Craft* craft = nullptr;
	int id = payload.get("craftId", -1).asInt();
	std::string type = payload.get("craftType", "").asString();
	for (Craft* candidate : *base->getCrafts())
		if (candidate->getId() == id && candidate->getRules()->getType() == type)
		{ craft = candidate; break; }
	if (!craft) { failReason = "craft not found"; return false; }

	int soldierId = payload.get("soldierId", -1).asInt();
	int soldierOwner = payload.get("soldierOwner", seat).asInt();
	Soldier* soldier = nullptr;
	for (Soldier* candidate : *base->getSoldiers())
		if (candidate->getId() == soldierId
			&& candidate->getOwnerPlayerId() == soldierOwner)
		{ soldier = candidate; break; }
	if (!soldier) { failReason = "soldier not found"; return false; }
	if (soldier->getOwnerPlayerId() != seat)
		{ failReason = "soldier not owned by player"; return false; }

	bool onOff = payload.get("onOff", false).asBool();
	if (soldier->getCraft() && soldier->getCraft()->getStatus() == "STR_OUT")
		{ failReason = "craft out on mission"; return false; }
	if (onOff && soldier->getCraft() != craft)
	{
		if (!soldier->hasFullHealth())
			{ failReason = "STR_SOLDIER_NOT_APPROVED"; return false; }
		int space = craft->getSpaceAvailable();
		if (connectionTCP::isSeparateEconomyStatic())
		{
			// The requesting player's share, not the host's own.
			space = craft->getSpaceAvailableTo(seat);
		}
		if (craft->validateAddingSoldier(space, soldier) != CPE_None)
			{ failReason = "STR_NOT_ENOUGH_CRAFT_SPACE"; return false; }
	}
	return true;
}

bool validateVehicleEquip(Game* game, const Json::Value& payload, Base* base,
	int /*seat*/, int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!game || !base) { failReason = "base not found"; return false; }
	const RuleItem* item = game->getMod()->getItem(
		payload.get("item", "").asString(), false);
	if (!item || !item->getVehicleUnit())
		{ failReason = "unknown vehicle"; return false; }
	return true;
}

bool validateCraftEquip(Game* game, const Json::Value& payload, Base* base,
	int seat, int64_t& cost, std::string& failReason)
{
	cost = 0;
	if (!game || !base) { failReason = "base not found"; return false; }
	const RuleItem* item = game->getMod()->getItem(
		payload.get("item", "").asString(), false);
	if (!item) { failReason = "unknown item"; return false; }
	if (item->getVehicleUnit())
		return validateVehicleEquip(game, payload, base, seat, cost, failReason);
	if (!base->isOwnedByPlayer(connectionTCP::seatName(seat)))
	{
		failReason = "Only the base owner can change craft equipment";
		return false;
	}
	return true;
}

int vehicleSelectionCount(Game* game, Craft* craft,
	const std::string& itemType, int seat)
{
	if (!game || !game->getSavedGame() || !craft) return 0;
	const std::string player = connectionTCP::seatName(seat);
	reconcileVehicleOwners(craft);
	int selected = 0;
	for (const Vehicle* vehicle : *craft->getVehicles())
		if (vehicle && vehicle->getRules()->getType() == itemType
			&& vehicle->getOwnerPlayerName() == player)
			++selected;
	return selected;
}

void applyVehicleEquip(Game* game, Json::Value& payload, Base* base, int seat)
{
	if (!game || !base) return;
	Craft* craft = nullptr;
	const int craftId = payload.get("craftId", -1).asInt();
	const std::string craftType = payload.get("craftType", "").asString();
	for (Craft* candidate : *base->getCrafts())
		if (candidate->getId() == craftId
			&& candidate->getRules()->getType() == craftType)
		{ craft = candidate; break; }
	const RuleItem* item = game->getMod()->getItem(
		payload.get("item", "").asString(), false);
	if (!craft || !item || !item->getVehicleUnit()) return;

	ItemContainer* store = base->getStorageItems();
	const int current = vehicleSelectionCount(game, craft, item->getType(), seat);
	const std::string playerName = connectionTCP::seatName(seat);
	int target = std::max(0, payload.get("count", 0).asInt());
	const std::string ownerPlayerName = base->getOwnerPlayerName();
	int ownerSeat = seatForPlayerName(ownerPlayerName);
	if (ownerSeat < 0) ownerSeat = 0;
	if (target > current)
	{
		const int requestedAdd = target - current;
		int add = std::min(requestedAdd, store->getItem(item));
		const int size = item->getVehicleUnit()->getArmor()->getTotalSize();
		// The authoritative host must validate against the requesting player's
		// quota, not against the host process's local seat.
		add = std::min(add, craft->validateAddingVehicles(size, seat));
		const RuleItem* ammo = item->getVehicleClipAmmo();
		const int ammoPerVehicle = item->getVehicleClipsLoaded();
		if (ammo && ammoPerVehicle > 0)
			add = std::min(add, store->getItem(ammo) / ammoPerVehicle);
		for (int i = 0; i < add; ++i)
		{
			store->removeItem(item, 1);
			if (ammo && ammoPerVehicle > 0)
				store->removeItem(ammo, ammoPerVehicle);
			Vehicle* vehicle = new Vehicle(item, item->getVehicleClipSize(), size);
			vehicle->setOwnerPlayerName(playerName);
			vehicle->setCoop(seat);
			craft->getVehicles()->push_back(vehicle);
		}
		// A base owner has priority if both seats selected the only physical tank.
		if (seat == ownerSeat && add < requestedAdd)
		{
			int claim = requestedAdd - add;
			for (Vehicle* vehicle : *craft->getVehicles())
				if (claim > 0 && vehicle && vehicle->getRules() == item
					&& vehicle->getOwnerPlayerName() != ownerPlayerName)
				{
					vehicle->setOwnerPlayerName(ownerPlayerName);
					vehicle->setCoop(ownerSeat);
					--claim;
				}
		}
	}
	else if (target < current)
	{
		const int remove = current - target;
		const RuleItem* ammo = item->getVehicleClipAmmo();
		const int ammoPerVehicle = item->getVehicleClipsLoaded();
		for (int i = 0; i < remove; ++i)
		{
			auto it = std::find_if(craft->getVehicles()->begin(),
				craft->getVehicles()->end(), [item, &playerName](Vehicle* vehicle)
				{
					return vehicle && vehicle->getRules() == item
						&& vehicle->getOwnerPlayerName() == playerName;
				});
			if (it == craft->getVehicles()->end()) break;
			delete *it;
			craft->getVehicles()->erase(it);
			store->addItem(item, 1);
			if (ammo && ammoPerVehicle > 0)
				store->addItem(ammo, ammoPerVehicle);
		}
	}
	craft->resetCustomDeployment();
	// Vehicle count alone cannot replicate an owner-priority claim because the
	// count does not change. The host therefore appends persistent player names;
	// replicas derive their current runtime seats from those names.
	if (connectionTCP::getHost())
	{
		Json::Value owners(Json::arrayValue);
		for (Vehicle* vehicle : *craft->getVehicles())
			if (vehicle && vehicle->getRules() == item)
				owners.append(vehicle->getOwnerPlayerName());
		payload["vehicleOwners"] = owners;
	}
	else if (payload["vehicleOwners"].isArray())
	{
		Json::ArrayIndex index = 0;
		for (Vehicle* vehicle : *craft->getVehicles())
			if (vehicle && vehicle->getRules() == item
				&& index < payload["vehicleOwners"].size())
			{
				const std::string owner = payload["vehicleOwners"][index++].asString();
				vehicle->setOwnerPlayerName(owner);
				const int ownerSeat = seatForPlayerName(owner);
				if (ownerSeat >= 0) vehicle->setCoop(ownerSeat);
			}
	}
	payload["count"] = vehicleSelectionCount(game, craft, item->getType(), seat);
}

void submitCraftEquip(Game* game, Craft* craft, const std::string& itemType,
	int desiredOnCraft)
{
	if (!craft) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["item"] = itemType;
	p["count"] = desiredOnCraft;
	submitLocalCmd(game, "craft_equip", findBaseIndex(game, craft->getBase()), p);
}

void submitCraftRearm(Game* game, Craft* craft, int slot,
	const std::string& weaponType)
{
	if (!craft) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["slot"] = slot;
	p["weapon"] = weaponType;
	submitLocalCmd(game, "craft_rearm", findBaseIndex(game, craft->getBase()), p);
}

void submitCraftAssign(Game* game, Craft* craft, Soldier* soldier, bool onOff)
{
	if (!craft || !soldier) return;
	Json::Value p;
	p["craftId"] = craft->getId();
	p["craftType"] = craft->getRules()->getType();
	p["soldierId"] = soldier->getId();
	p["soldierOwner"] = soldier->getOwnerPlayerId();
	p["onOff"] = onOff;
	submitLocalCmd(game, "craft_assign", findBaseIndex(game, craft->getBase()), p);
}

void submitSoldierArmor(Game* game, Base* base, Soldier* soldier,
	const std::string& armorType)
{
	if (!base || !soldier) return;
	Json::Value p;
	p["soldierId"] = soldier->getId();
	p["armor"] = armorType;
	submitLocalCmd(game, "soldier_armor", findBaseIndex(game, base), p);
}

namespace
{
/// The marker EquipmentLayoutItem writes for an empty slot in ammoItemSlots.
const char* const EmptyAmmoSlot = "NONE";

/// Only a client with a wallet of its own sends its saved templates to its player profile: the host's own set stays in its world's template slots, and the templates of a PvP campaign's one X-COM player are the world's slots (SharedEcon).
bool sendsOwnTemplates(Game* game)
{
	return game && game->getSavedGame() && game->getCoopMod()
		&& game->getCoopMod()->isSeparateEconomy()
		&& game->getCoopMod()->isCampaignReplica()
		&& !game->getSavedGame()->pvpOneWorldAlienHere();
}

LayoutTemplate layoutTemplateFromJson(const Json::Value& payload)
{
	LayoutTemplate slot;
	slot.name = payload.get("name", "").asString();
	slot.armor = payload.get("armor", "").asString();
	for (const Json::Value& entry : payload["items"])
	{
		LayoutTemplateItem item;
		item.itemType = entry.get("itemType", "").asString();
		item.slot = entry.get("slot", "").asString();
		item.slotX = entry.get("slotX", 0).asInt();
		item.slotY = entry.get("slotY", 0).asInt();
		for (const Json::Value& ammo : entry["ammo"])
			item.ammo.push_back(ammo.asString());
		item.fuseTimer = entry.get("fuseTimer", -1).asInt();
		item.fixed = entry.get("fixed", false).asBool();
		slot.items.push_back(item);
	}
	return slot;
}

CraftLoadoutTemplate craftTemplateFromJson(const Json::Value& payload)
{
	CraftLoadoutTemplate slot;
	slot.name = payload.get("name", "").asString();
	const Json::Value& items = payload["items"];
	if (items.isObject())
		for (const std::string& type : items.getMemberNames())
			if (items[type].asInt() > 0)
				slot.items[type] = items[type].asInt();
	return slot;
}
}

void submitLayoutTemplate(Game* game, int index)
{
	if (!sendsOwnTemplates(game) || index < 0
		|| index >= SavedGame::MAX_EQUIPMENT_LAYOUT_TEMPLATES)
		return;
	SavedGame* save = game->getSavedGame();
	Json::Value p;
	p["kind"] = "layout";
	p["index"] = index;
	p["name"] = save->getGlobalEquipmentLayoutName(index);
	p["armor"] = save->getGlobalEquipmentLayoutArmor(index);
	Json::Value items(Json::arrayValue);
	for (const EquipmentLayoutItem* layoutItem : *save->getGlobalEquipmentLayout(index))
	{
		Json::Value entry;
		entry["itemType"] = layoutItem->getItemType()->getType();
		entry["slot"] = layoutItem->getSlot()->getId();
		entry["slotX"] = layoutItem->getSlotX();
		entry["slotY"] = layoutItem->getSlotY();
		int used = 0;
		for (int a = 0; a < RuleItem::AmmoSlotMax; ++a)
			if (layoutItem->getAmmoItemForSlot(a)) used = a + 1;
		Json::Value ammo(Json::arrayValue);
		for (int a = 0; a < used; ++a)
			ammo.append(layoutItem->getAmmoItemForSlot(a)
				? layoutItem->getAmmoItemForSlot(a)->getType() : std::string());
		entry["ammo"] = ammo;
		entry["fuseTimer"] = layoutItem->getFuseTimer();
		entry["fixed"] = layoutItem->isFixed();
		items.append(entry);
	}
	p["items"] = items;
	// No base: a template belongs to the player, not to a base.
	submitLocalCmd(game, "equipment_template", -1, p);
}

void submitCraftLoadoutTemplate(Game* game, int index)
{
	if (!sendsOwnTemplates(game) || index < 0
		|| index >= SavedGame::MAX_CRAFT_LOADOUT_TEMPLATES)
		return;
	SavedGame* save = game->getSavedGame();
	Json::Value p;
	p["kind"] = "craft";
	p["index"] = index;
	p["name"] = save->getGlobalCraftLoadoutName(index);
	Json::Value items(Json::objectValue);
	for (const auto& entry : *save->getGlobalCraftLoadout(index)->getContents())
		if (entry.first && entry.second > 0)
			items[entry.first->getType()] = entry.second;
	p["items"] = items;
	submitLocalCmd(game, "equipment_template", -1, p);
}

bool validateEquipmentTemplate(Game* game, const Json::Value& payload, Base* /*base*/,
	int seat, int64_t& /*cost*/, std::string& failReason)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	const Mod* mod = game ? game->getMod() : nullptr;
	if (!save || !mod || !save->isSeparateCoopCampaign())
	{
		failReason = "Equipment templates are kept per player only in a Separate campaign.";
		return false;
	}
	// Seat 0 is the host's player, whose templates are the world's own slots.
	if (seat <= 0 || connectionTCP::seatName(seat).empty())
	{
		failReason = "Equipment template from an unknown player.";
		return false;
	}
	if (!payload.isObject() || !payload.get("kind", "").isString()
		|| !payload.get("index", -1).isInt() || !payload.get("name", "").isString()
		|| !payload.get("armor", "").isString())
	{
		failReason = "Malformed equipment template.";
		return false;
	}
	const std::string kind = payload.get("kind", "").asString();
	const int index = payload.get("index", -1).asInt();
	if (kind == "layout")
	{
		if (index < 0 || index >= SavedGame::MAX_EQUIPMENT_LAYOUT_TEMPLATES)
		{
			failReason = "Equipment template slot out of range.";
			return false;
		}
		const std::string armor = payload.get("armor", "").asString();
		if (!armor.empty() && !mod->getArmor(armor, false))
		{
			failReason = "Equipment template with an unknown armor: " + armor;
			return false;
		}
		const Json::Value& items = payload["items"];
		if (!items.isNull() && !items.isArray())
		{
			failReason = "Equipment template without an item list.";
			return false;
		}
		for (const Json::Value& entry : items)
		{
			if (!entry.isObject() || !entry.get("itemType", "").isString()
				|| !entry.get("slot", "").isString()
				|| (!entry["ammo"].isNull() && !entry["ammo"].isArray()))
			{
				failReason = "Equipment template with a malformed item.";
				return false;
			}
			const std::string type = entry.get("itemType", "").asString();
			const std::string slot = entry.get("slot", "").asString();
			if (!mod->getItem(type, false) || !mod->getInventory(slot, false))
			{
				failReason = "Equipment template with an unknown item or slot: " + type + " / " + slot;
				return false;
			}
			for (const Json::Value& ammo : entry["ammo"])
				if (!ammo.isString() || (!ammo.asString().empty() && !mod->getItem(ammo.asString(), false)))
				{
					failReason = "Equipment template with an unknown ammo: " + ammo.asString();
					return false;
				}
		}
		return true;
	}
	if (kind == "craft")
	{
		if (index < 0 || index >= SavedGame::MAX_CRAFT_LOADOUT_TEMPLATES)
		{
			failReason = "Craft loadout template slot out of range.";
			return false;
		}
		const Json::Value& items = payload["items"];
		if (!items.isNull() && !items.isObject())
		{
			failReason = "Craft loadout template without an item list.";
			return false;
		}
		if (items.isObject())
			for (const std::string& type : items.getMemberNames())
				if (!mod->getItem(type, false) || !items[type].isInt())
				{
					failReason = "Craft loadout template with an unknown item: " + type;
					return false;
				}
		return true;
	}
	failReason = "Unknown equipment template kind: " + kind;
	return false;
}

void applyEquipmentTemplate(Game* game, Json::Value& payload, Base* /*base*/, int seat)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	const std::string player = connectionTCP::seatName(seat);
	if (!save || player.empty())
		return;
	CampaignData& campaign = save->getSeparateCampaign();
	campaign.ensurePlayers(std::vector<std::string>{ player });
	CampaignData::PlayerState* profile = campaign.getPlayer(player);
	if (!profile)
		return;
	EquipmentTemplates& templates = profile->equipmentTemplates;
	const std::string kind = payload.get("kind", "").asString();
	const int index = payload.get("index", -1).asInt();
	if (kind == "layout")
	{
		LayoutTemplate slot = layoutTemplateFromJson(payload);
		if (slot.empty())
			templates.layouts.erase(index);
		else
			templates.layouts[index] = slot;
	}
	else if (kind == "craft")
	{
		CraftLoadoutTemplate slot = craftTemplateFromJson(payload);
		if (slot.empty())
			templates.craftLoadouts.erase(index);
		else
			templates.craftLoadouts[index] = slot;
	}
}

void setStartingTemplates(Game* game, const std::string& playerName, int difficulty)
{
	SavedGame* save = game ? game->getSavedGame() : nullptr;
	Mod* mod = game ? game->getMod() : nullptr;
	if (!save || !mod || playerName.empty())
		return;
	const YAML::YamlRootNodeReader startingBase(
		mod->getStartingBase(static_cast<GameDifficulty>(difficulty)), "(starting base template)");
	EquipmentTemplates templates;
	templates.load(startingBase["globalTemplates"]);
	CampaignData& campaign = save->getSeparateCampaign();
	campaign.ensurePlayers(std::vector<std::string>{ playerName });
	if (CampaignData::PlayerState* profile = campaign.getPlayer(playerName))
		profile->equipmentTemplates = templates;
}

void EquipmentTemplates::load(const YAML::YamlNodeReader& reader)
{
	layouts.clear();
	craftLoadouts.clear();
	if (!reader)
		return;
	for (int j = 0; j < SavedGame::MAX_EQUIPMENT_LAYOUT_TEMPLATES; ++j)
	{
		const std::string n = std::to_string(j);
		LayoutTemplate slot;
		for (const auto& entry : reader[ryml::to_csubstr("globalEquipmentLayout" + n)].children())
		{
			LayoutTemplateItem item;
			item.itemType = entry["itemType"].readVal<std::string>("");
			item.slot = entry["slot"].readVal<std::string>("");
			item.slotX = entry["slotX"].readVal(0);
			item.slotY = entry["slotY"].readVal(0);
			if (const auto& ammoSlots = entry["ammoItemSlots"])
			{
				for (const auto& ammo : ammoSlots.children())
				{
					const std::string type = ammo.readVal<std::string>("");
					item.ammo.push_back(type == EmptyAmmoSlot ? std::string() : type);
				}
			}
			else if (const auto& ammo = entry["ammoItem"])
			{
				item.ammo.push_back(ammo.readVal<std::string>(""));
			}
			item.fuseTimer = entry["fuseTimer"].readVal(-1);
			item.fixed = entry["fixed"].readVal(false);
			slot.items.push_back(item);
		}
		if (const auto& name = reader[ryml::to_csubstr("globalEquipmentLayoutName" + n)])
			slot.name = name.readVal<std::string>("");
		if (const auto& armor = reader[ryml::to_csubstr("globalEquipmentLayoutArmor" + n)])
			slot.armor = armor.readVal<std::string>("");
		if (!slot.empty())
			layouts[j] = slot;
	}
	for (int j = 0; j < SavedGame::MAX_CRAFT_LOADOUT_TEMPLATES; ++j)
	{
		const std::string n = std::to_string(j);
		CraftLoadoutTemplate slot;
		if (const auto& loadout = reader[ryml::to_csubstr("globalCraftLoadout" + n)])
			for (const auto& item : loadout.children())
			{
				const int qty = item.readVal<int>(0);
				if (qty > 0)
					slot.items[item.readKey<std::string>()] = qty;
			}
		if (const auto& name = reader[ryml::to_csubstr("globalCraftLoadoutName" + n)])
			slot.name = name.readVal<std::string>("");
		if (!slot.empty())
			craftLoadouts[j] = slot;
	}
}

void EquipmentTemplates::save(YAML::YamlNodeWriter writer) const
{
	writer.setAsMap();
	for (const auto& entry : layouts)
	{
		const std::string n = std::to_string(entry.first);
		const LayoutTemplate& slot = entry.second;
		if (!slot.items.empty())
		{
			YAML::YamlNodeWriter list = writer[writer.saveString("globalEquipmentLayout" + n)];
			list.setAsSeq();
			for (const LayoutTemplateItem& item : slot.items)
			{
				// The same shape EquipmentLayoutItem::save writes.
				YAML::YamlNodeWriter itemWriter = list.write();
				itemWriter.setAsMap();
				itemWriter.setFlowStyle();
				itemWriter.write("itemType", item.itemType);
				itemWriter.write("slot", item.slot);
				if (item.slotX != 0)
					itemWriter.write("slotX", item.slotX);
				if (item.slotY != 0)
					itemWriter.write("slotY", item.slotY);
				if (!item.ammo.empty() && !item.ammo[0].empty())
					itemWriter.write("ammoItem", item.ammo[0]);
				size_t used = item.ammo.size();
				while (used > 0 && item.ammo[used - 1].empty())
					--used;
				if (used > 0)
				{
					YAML::YamlNodeWriter ammoWriter = itemWriter["ammoItemSlots"];
					ammoWriter.setAsSeq();
					for (size_t a = 0; a < used; ++a)
						ammoWriter.write(item.ammo[a].empty() ? std::string(EmptyAmmoSlot) : item.ammo[a]);
				}
				if (item.fuseTimer >= 0)
					itemWriter.write("fuseTimer", item.fuseTimer);
				if (item.fixed)
					itemWriter.write("fixed", item.fixed);
			}
		}
		if (!slot.name.empty())
			writer.write(writer.saveString("globalEquipmentLayoutName" + n), slot.name);
		if (!slot.armor.empty())
			writer.write(writer.saveString("globalEquipmentLayoutArmor" + n), slot.armor);
	}
	for (const auto& entry : craftLoadouts)
	{
		const std::string n = std::to_string(entry.first);
		const CraftLoadoutTemplate& slot = entry.second;
		if (!slot.items.empty())
		{
			YAML::YamlNodeWriter items = writer[writer.saveString("globalCraftLoadout" + n)];
			items.setAsMap();
			for (const auto& item : slot.items)
				items.write(items.saveString(item.first), item.second);
		}
		if (!slot.name.empty())
			writer.write(writer.saveString("globalCraftLoadoutName" + n), slot.name);
	}
}

void hostLandingPrompt(Game* game, Craft* craft, int seat, int shade, int number, const std::vector<int>& answered)
{
	if (!game || !craft || !(game->getCoopMod()->isSharedCampaign() || game->getCoopMod()->isSeparateCampaign())
		|| game->getCoopMod()->isSharedCampaign() || !game->getCoopMod()->getServerOwner()) return;
	Json::Value payload;
	payload["craftId"] = craft->getId();
	payload["craftType"] = craft->getRules()->getType();
	payload["initiatorSeat"] = seat;
	payload["shade"] = shade;
	payload["number"] = number;
	payload["answered"] = Json::Value(Json::arrayValue);
	for (int player : answered)
		payload["answered"].append(player);
	submitLocalCmd(game, "land_prompt", findBaseIndex(game, craft->getBase()), payload);
}

void submitLandReply(Game* game, Craft* craft, bool yes, bool patrol)
{
	if (!game || !craft) return;
	if (game->getCoopMod()->getServerOwner())
	{
		GeoscapeState* gs = geo(game);
		if (gs)
			gs->sharedLandingReply(craft, connectionTCP::localSeat(), yes, patrol, true /*hostDialogAnswered*/);
	}
	else
	{
		Json::Value payload;
		payload["craftId"] = craft->getId();
		payload["craftType"] = craft->getRules()->getType();
		payload["yes"] = yes;
		payload["patrol"] = patrol;
		const int seq = submitLocalCmd(game, "land_reply", findBaseIndex(game, craft->getBase()), payload);
		// coop: the host's refusal of this landing answer closes the X-COM player's "Waiting for" box
		if (yes && CoopSide::xcomReplicaOnOneWorld(game->getSavedGame()))
			g_xcomLandReplySeq = seq;
	}
}

void broadcastLandClose(Game* game, Craft* craft)
{
	if (!game || !craft || !game->getCoopMod()->getServerOwner()) return;
	Json::Value payload;
	payload["craftId"] = craft->getId();
	payload["craftType"] = craft->getRules()->getType();
	submitLocalCmd(game, "land_close", findBaseIndex(game, craft->getBase()), payload);
}

void requestCydonia(Game* game, Craft* craft)
{
	if (!game || !craft || !game->getCoopMod()) return;
	Json::Value msg = craftMessage("separate_cydonia_request", game, craft);
	if (game->getCoopMod()->getServerOwner()) onMessage(game, "separate_cydonia_request", msg);
	else game->getCoopMod()->sendTCPPacketData(msg.toStyledString());
}

void startFinalMission(Game* game, const std::string& craftText)
{
	Json::Value ref;
	Json::Reader reader;
	Craft* craft = reader.parse(craftText, ref) ? resolveCraft(game, ref) : nullptr;
	if (!craft || game->getSavedGame()->getSavedBattle())
	{
		Log(LOG_INFO) << "[coop] the final mission does not start: " << (craft ? "a battle runs" : "its craft is gone");
		return;
	}
	if (game->getSavedGame()->pvpOneWorldAlienHere())
	{
		if (GeoscapeState* gs = geo(game))
			gs->queueXcomBattleRequest(craft, true, true, false);
		return;
	}
	// The windows on this craft close: the player who asked still has the destination window open.
	coopCloseMirrorHolders(game, { craft });
	ConfirmCydoniaState* confirm = new ConfirmCydoniaState(craft);
	game->pushState(confirm);
	game->popState();
	confirm->startAgreedMission();
}

void refuseXcomBattle(Game* game, const std::string& message)
{
	if (!game || !game->getCoopMod() || !game->getCoopMod()->getServerOwner() || !game->getSavedGame()
		|| !game->getSavedGame()->pvpOneWorldAlienHere())
		return;
	Json::Value msg;
	msg["state"] = "separate_battle_refused";
	msg["message"] = message;
	CoopNet::sendToSide((int)FACTION_PLAYER, msg); // an alien player beside the host asked for no battle
	Log(LOG_INFO) << "[coop] host: the X-COM player's battle request started no battle";
}

bool baseDefenseShared(Game* game)
{
	return game && game->getCoopMod() && connectionTCP::getCoopStatic() && game->getCoopMod()->getServerOwner()
		&& game->getSavedGame() && CoopSide::pvpOneWorld(game->getSavedGame());
}

void openBaseDefense(Game* game, BaseDefenseState* window, Base* base, Ufo* ufo)
{
	if (!game || !game->getCoopMod() || !window)
		return;
	g_baseDefense = BaseDefenseRecord();
	g_baseDefense.save = game->getSavedGame();
	g_baseDefense.view = window->coopView();
	g_baseDefense.window = window;
	g_baseDefense.base = base;
	g_baseDefense.ufo = ufo;
	game->getCoopMod()->sendTCPPacketData(baseDefenseMessage("base_defense_open", g_baseDefense.view, true).toStyledString());
	Log(LOG_INFO) << "[coop] base defence: window sent to the partner";
}

void sendBaseDefenseShots(Game* game, const BaseDefenseView& view)
{
	if (!game || !game->getCoopMod())
		return;
	if (recordOpen(game, view.attack))
	{
		g_baseDefense.view.rolled = view.rolled;
		g_baseDefense.view.skipped = view.skipped;
		g_baseDefense.view.destroyed = view.destroyed;
		g_baseDefense.view.shots = view.shots;
		g_baseDefense.view.ufoDamage = view.ufoDamage;
		g_baseDefense.view.ufoShield = view.ufoShield;
		g_baseDefense.view.ufoStatus = view.ufoStatus;
	}
	game->getCoopMod()->sendTCPPacketData(baseDefenseMessage("base_defense_shots", view, false).toStyledString());
	if (view.skipped)
		Log(LOG_INFO) << "[coop] base defence: the X-COM player let them in";
	else
		Log(LOG_INFO) << "[coop] base defence: shots rolled (" << view.shots.size() << ", destroyed " << (view.destroyed ? 1 : 0) << ")";
}

void baseDefenseChoice(Game* game, bool start)
{
	if (!game || !game->getCoopMod())
		return;
	Json::Value msg;
	msg["state"] = "base_defense_choice";
	msg["attack"] = g_baseDefense.view.attack;
	msg["start"] = start;
	game->getCoopMod()->sendTCPPacketData(msg.toStyledString());
}

void baseDefenseOk(Game* game, bool destroyed)
{
	if (!game || !game->getCoopMod())
		return;
	if (game->getCoopMod()->getServerOwner())
	{
		if (!recordOpen(game, g_baseDefense.view.attack))
			return;
		if (destroyed)
		{
			g_baseDefense = BaseDefenseRecord();
			Log(LOG_INFO) << "[coop] base defence: the defences destroyed the UFO";
			return;
		}
		g_baseDefense.hostOk = true;
		g_baseDefense.window = nullptr;
		if (g_baseDefense.allClientsOk())
		{
			g_baseDefense.start = true;
			Log(LOG_INFO) << "[coop] base defence: both players pressed OK";
		}
		else
		{
			// the host waits for the OK of the others; the last one closes the box
			game->pushState(new CoopState(3));
		}
		return;
	}
	// The partner reads the attack from the window it opened: a new world stream may have replaced its world since.
	Json::Value msg;
	msg["state"] = "base_defense_ok";
	msg["attack"] = g_baseDefense.view.attack;
	game->getCoopMod()->sendTCPPacketData(msg.toStyledString());
	g_baseDefense.window = nullptr;
	if (destroyed)
	{
		g_baseDefense = BaseDefenseRecord();
	}
	else
	{
		clearXcomBattleRefusal();
		game->pushState(new CoopState(3));
	}
}

void baseDefenseWindowGone(BaseDefenseState* window)
{
	if (window && g_baseDefense.window == window)
		g_baseDefense.window = nullptr;
}

bool takeBaseDefenseStart(Game* game, Base** base, Ufo** ufo)
{
	if (!g_baseDefense.start || !game || !game->getSavedGame())
		return false;
	SavedGame* save = game->getSavedGame();
	Base* b = g_baseDefense.base;
	Ufo* u = g_baseDefense.ufo;
	const bool sameWorld = g_baseDefense.save == save;
	g_baseDefense = BaseDefenseRecord();
	if (!sameWorld
		|| std::find(save->getBases()->begin(), save->getBases()->end(), b) == save->getBases()->end()
		|| std::find(save->getUfos()->begin(), save->getUfos()->end(), u) == save->getUfos()->end())
		return false;
	*base = b;
	*ufo = u;
	return true;
}

void closePartnerWait(Game* game)
{
	if (!game || !game->getCoopMod() || !game->getCoopMod()->getServerOwner())
		return;
	Json::Value msg;
	msg["state"] = "separate_battle_refused";
	msg["message"] = "";
	game->getCoopMod()->sendTCPPacketData(msg.toStyledString());
}

void baseDefensePartnerLost(Game* game)
{
	if (game && game->getCoopMod() && game->getCoopMod()->getServerOwner() && recordOpen(game, g_baseDefense.view.attack)
		&& !g_baseDefense.allClientsOk())
		g_baseDefense.resend = true;
}

void resendBaseDefense(Game* game)
{
	if (!game || !game->getCoopMod() || !game->getCoopMod()->getServerOwner() || !g_baseDefense.resend
		|| !recordOpen(game, g_baseDefense.view.attack))
		return;
	g_baseDefense.resend = false;
	// A client that still has the window open ignores it, and one that pressed OK waits with a box over its globe.
	const Json::Value msg = baseDefenseMessage("base_defense_open", g_baseDefense.view, true);
	for (int seat : g_baseDefense.clientsOk.without(CoopPlayers::clients()))
		CoopNet::sendTo(seat, msg);
	Log(LOG_INFO) << "[coop] base defence: sent again after the rejoin";
}

void startXcomCydonia(Game* game, Craft* craft)
{
	bool alive = false;
	for (auto* base : *game->getSavedGame()->getBases())
		for (auto* c : *base->getCrafts())
			alive = alive || c == craft;
	if (!alive || game->getSavedGame()->getSavedBattle())
	{
		refuseXcomBattle(game, "");
		return;
	}
	// The confirmation is pushed and popped once, as the X-COM player's own pop of it; the alien host's globe stays
	// under the battle. Seats come from the game mode's faction rule, so the YES handler's seat pass is not needed.
	ConfirmCydoniaState* confirm = new ConfirmCydoniaState(craft);
	game->pushState(confirm);
	game->popState();
	confirm->startCoopMission();
	if (!game->getSavedGame()->getSavedBattle())
		refuseXcomBattle(game, "");
}

bool takeXcomBattleRefusal(std::string* message)
{
	if (!g_xcomRefused)
		return false;
	g_xcomRefused = false;
	if (message)
		*message = g_xcomRefusedMessage;
	g_xcomRefusedMessage.clear();
	return true;
}

void clearXcomBattleRefusal()
{
	g_xcomRefused = false;
	g_xcomRefusedMessage.clear();
}

void onCommandFailed(int seq)
{
	if (seq == 0 || seq != g_xcomLandReplySeq)
		return;
	g_xcomLandReplySeq = 0;
	g_xcomRefused = true; // the fail box shows the reason; the "Waiting for" box closes once that box is dismissed
	g_xcomRefusedMessage.clear();
	Log(LOG_INFO) << "[coop] client: the host started no battle";
}

void hostGeoscapeEvent(Game* game, const std::string& eventName,
	const std::string& researchName, const std::string& bonusResearchName,
	const std::string& ownerPlayerName, const GeoscapeEventDisplay* display)
{
	if (!game || eventName.empty() || !game->getCoopMod()
		|| !game->getCoopMod()->getServerOwner() || !game->getSavedGame()
		|| !game->getCoopMod()->isSeparateCampaign())
		return;
	Json::Value msg;
	msg["state"] = "separate_geoscape_event";
	msg["event"] = eventName;
	msg["ownerPlayerName"] = ownerPlayerName;
	std::string resolvedResearchName = researchName;
	if (resolvedResearchName.empty() && game->getMod())
		if (const RuleEvent* eventRule = game->getMod()->getEvent(eventName, false))
			for (const RuleResearch* rule : eventRule->getResearchList())
				if (rule && game->getSavedGame()->isResearched(rule, false))
				{
					resolvedResearchName = !rule->getLookup()
						? rule->getName() : rule->getLookup()->getName();
					break;
				}
	msg["researchName"] = resolvedResearchName;
	msg["bonusResearchName"] = bonusResearchName;
	Json::Value discovered(Json::arrayValue);
	// PvP: the event's research travels by research_grant instead.
	if (game->getCoopMod()->_enable_research_sync && game->getCoopMod()->isSeparateEconomy())
		for (const RuleResearch* rule : game->getSavedGame()->getDiscoveredResearch())
			if (rule) discovered.append(rule->getName());
	msg["discoveredResearch"] = discovered;
	// Private research: eventLogic gave the event's topics to the owner's
	// profile, not to the canonical list, so carry that profile instead.
	// An event without an owner gives them to the player of the first base.
	Json::Value ownerResearch(Json::arrayValue);
	std::string researchPlayer = ownerPlayerName;
	if (researchPlayer.empty() && display && game->getSavedGame()->usesSeparatePrivateResearch())
	{
		researchPlayer = display->researchPlayer;
		msg["researchPlayer"] = researchPlayer;
	}
	if (!game->getCoopMod()->_enable_research_sync && !researchPlayer.empty())
		if (const auto* player = game->getSavedGame()->getSeparateCampaign().getPlayer(researchPlayer))
			for (const std::string& name : player->completedResearch)
				ownerResearch.append(name);
	msg["ownerResearch"] = ownerResearch;
	if (display && game->getCoopMod()->isSeparateEconomy()) // PvP with one X-COM player: research_grant carries the entries
		msg["diary"] = SharedEcon::lastDiaryEntries(game, display->diary);
	// The event may have changed its owner's wallet; the replica only displays
	// the event, so it adopts the authoritative balances instead.
	Json::Value playerFunds(Json::objectValue);
	for (const std::string& playerName : game->getSavedGame()->economyPlayers())
		playerFunds[playerName] = Json::Value::Int64(
			game->getSavedGame()->getSeparatePlayerFunds(playerName));
	msg["playerFunds"] = playerFunds;
	if (display)
	{
		msg["place"] = display->place;
		Json::Value rows(Json::arrayValue);
		for (const auto& row : display->rows)
		{
			Json::Value item(Json::arrayValue);
			item.append(row.first);
			item.append(row.second);
			rows.append(item);
		}
		msg["rows"] = rows;
		// What eventLogic gave or took at the owner's bases.
		Json::Value rewards;
		Json::CharReaderBuilder builder;
		std::istringstream text(display->rewards);
		std::string errors;
		if (!display->rewards.empty() && Json::parseFromStream(builder, text, &rewards, &errors))
			msg["rewards"] = rewards;
	}
	game->getCoopMod()->sendTCPPacketData(msg.toStyledString());
}
void hostMissionResearch(Game* game, const AlienDeployment* deployment,
	const RuleResearch* research, const RuleResearch* bonus,
	const std::string& ownerPlayerName)
{
	if (!game || !research || !deployment || !game->getCoopMod()
		|| !game->getCoopMod()->isSeparateEconomy()
		|| !game->getCoopMod()->getServerOwner())
		return;
	Json::Value msg;
	msg["state"] = "separate_mission_research";
	msg["deployment"] = deployment->getType();
	msg["research"] = research->getName();
	msg["bonus"] = bonus ? bonus->getName() : std::string();
	msg["ownerPlayerName"] = ownerPlayerName;
	game->getCoopMod()->sendTCPPacketData(msg.toStyledString());
}

void CampaignData::clear()
{
	_players.clear();
	_completedFactions.clear();
	_pendingFactionRechecks.clear();
	_pendingFactionFinaleOwner.clear();
	_loadedFromSave = false;
	_missionOwnerCursor = 0;
	_researchSharingEnabled = false;
	_researchModeKnown = false;
}

void CampaignData::load(const YAML::YamlNodeReader& reader)
{
	clear();
	if (!reader)
		return;

	_loadedFromSave = true;
	// The research mode the campaign last ran with. A save without the key
	// predates it and is treated as private research, the default.
	_researchModeKnown = true;
	reader.tryRead("researchSharing", _researchSharingEnabled);
	reader.tryRead("missionOwnerCursor", _missionOwnerCursor);
	std::vector<std::string> completedFactions;
	reader.tryRead("completedFactions", completedFactions);
	_completedFactions.insert(completedFactions.begin(), completedFactions.end());
	reader.tryRead("pendingFactionRechecks", _pendingFactionRechecks);
	reader.tryRead("pendingFactionFinaleOwner", _pendingFactionFinaleOwner);
	for (const auto& playerReader : reader["players"].children())
	{
		const std::string name = playerReader["name"].readVal<std::string>("");
		if (name.empty())
			continue;

		PlayerState& player = _players[name];
		playerReader.tryRead("faction", player.faction);
		std::vector<std::string> factionResearch;
		playerReader.tryRead("factionResearch", factionResearch);
		player.factionResearch.insert(factionResearch.begin(), factionResearch.end());
		std::vector<std::string> completed;
		playerReader.tryRead("completedResearch", completed);
		player.completedResearch.insert(completed.begin(), completed.end());
		std::vector<std::string> disabled;
		playerReader.tryRead("disabledResearch", disabled);
		player.disabledResearch.insert(disabled.begin(), disabled.end());
		playerReader.tryRead("funds", player.funds);
		playerReader.tryRead("factionScores", player.factionScores);
		std::vector<std::string> generatedEvents;
		playerReader.tryRead("generatedEvents", generatedEvents);
		player.generatedEvents.insert(generatedEvents.begin(), generatedEvents.end());
		playerReader["missionRuns"].tryReadVal(player.missionRuns);
		// "missionMarkers" of an older save counted the scripts that named a marker, not the markers: it is not read.
		playerReader["ownMissionMarkers"].tryReadVal(player.missionMarkers);
		playerReader["ufopediaRuleStatus"].tryReadVal(player.ufopediaRuleStatus);
		player.equipmentTemplates.load(playerReader["equipmentTemplates"]);
		playerReader.tryRead("customRuleCraftDeployments", player.craftDeployments);
	}
}

void CampaignData::save(YAML::YamlNodeWriter writer) const
{
	writer.setAsMap();
	writer.write("version", 3);
	writer.write("researchSharing", _researchSharingEnabled);
	if (_missionOwnerCursor != 0)
		writer.write("missionOwnerCursor", _missionOwnerCursor);
	if (!_completedFactions.empty())
		writer.write("completedFactions", std::vector<std::string>(
			_completedFactions.begin(), _completedFactions.end()));
	if (!_pendingFactionRechecks.empty())
		writer.write("pendingFactionRechecks", _pendingFactionRechecks);
	if (!_pendingFactionFinaleOwner.empty())
		writer.write("pendingFactionFinaleOwner", _pendingFactionFinaleOwner);
	auto playersWriter = writer["players"];
	playersWriter.setAsSeq();
	for (const auto& entry : _players)
	{
		auto playerWriter = playersWriter.write();
		playerWriter.setAsMap();
		playerWriter.write("name", entry.first);
		if (!entry.second.faction.empty())
			playerWriter.write("faction", entry.second.faction);
		if (!entry.second.factionResearch.empty())
		{
			std::vector<std::string> factionResearch(
				entry.second.factionResearch.begin(), entry.second.factionResearch.end());
			playerWriter.write("factionResearch", factionResearch);
		}
		if (!entry.second.completedResearch.empty())
		{
			std::vector<std::string> completed(entry.second.completedResearch.begin(), entry.second.completedResearch.end());
			playerWriter.write("completedResearch", completed);
		}
		if (!entry.second.disabledResearch.empty())
			playerWriter.write("disabledResearch", std::vector<std::string>(
				entry.second.disabledResearch.begin(), entry.second.disabledResearch.end()));
		if (!entry.second.funds.empty())
			playerWriter.write("funds", entry.second.funds);
		if (!entry.second.factionScores.empty())
			playerWriter.write("factionScores", entry.second.factionScores);
		if (!entry.second.generatedEvents.empty())
			playerWriter.write("generatedEvents", std::vector<std::string>(
				entry.second.generatedEvents.begin(), entry.second.generatedEvents.end()));
		if (!entry.second.missionRuns.empty())
			playerWriter.write("missionRuns", entry.second.missionRuns);
		if (!entry.second.missionMarkers.empty())
			playerWriter.write("ownMissionMarkers", entry.second.missionMarkers);
		if (!entry.second.ufopediaRuleStatus.empty())
			playerWriter.write("ufopediaRuleStatus", entry.second.ufopediaRuleStatus);
		if (!entry.second.equipmentTemplates.empty())
			entry.second.equipmentTemplates.save(playerWriter["equipmentTemplates"]);
		if (!entry.second.craftDeployments.empty())
			playerWriter.write("customRuleCraftDeployments", entry.second.craftDeployments);
	}
}

void CampaignData::ensureFactionScores(const std::vector<std::string>& playerNames,
	size_t historySize)
{
	ensurePlayers(playerNames);
	if (historySize == 0) historySize = 1;
	for (const std::string& name : playerNames)
	{
		if (name.empty()) continue;
		std::vector<int>& scores = _players[name].factionScores;
		if (scores.size() > historySize)
			scores.erase(scores.begin(), scores.begin() + (scores.size() - historySize));
		else if (scores.size() < historySize)
			scores.insert(scores.begin(), historySize - scores.size(), 0);
	}
}

void CampaignData::newFactionScoreMonth(const std::vector<std::string>& playerNames,
	size_t historySize)
{
	ensureFactionScores(playerNames, historySize > 0 ? historySize - 1 : 0);
	for (const std::string& name : playerNames)
	{
		if (name.empty()) continue;
		std::vector<int>& scores = _players[name].factionScores;
		scores.push_back(0);
		if (scores.size() > historySize)
			scores.erase(scores.begin(), scores.begin() + (scores.size() - historySize));
	}
}

void CampaignData::addFactionScore(const std::string& playerName, int score)
{
	if (playerName.empty()) return;
	std::vector<int>& scores = _players[playerName].factionScores;
	if (scores.empty()) scores.push_back(0);
	scores.back() += score;
}

int CampaignData::getFactionScore(const std::string& playerName, size_t historyIndex) const
{
	const PlayerState* player = getPlayer(playerName);
	if (!player || historyIndex >= player->factionScores.size()) return 0;
	return player->factionScores[historyIndex];
}

int localFactionScore(Game* game, size_t historyIndex)
{
	if (!game || !game->getSavedGame() || !game->getCoopMod()
		|| !game->getCoopMod()->isSeparateEconomy()) return 0;
	const CampaignData& campaign = game->getSavedGame()->getSeparateCampaign();
	if (!campaign.haveDifferentFactions()) return 0;
	return campaign.getFactionScore(
		connectionTCP::seatName(connectionTCP::localSeat()), historyIndex);
}

bool CampaignData::wasEventGenerated(const std::string& playerName,
	const std::string& eventName) const
{
	// the players of one faction share its one-time events
	for (const auto& entry : _players)
		if (isSameFaction(entry.first, playerName) && entry.second.generatedEvents.count(eventName) != 0)
			return true;
	return false;
}

void CampaignData::addGeneratedEvent(const std::string& playerName,
	const std::string& eventName)
{
	if (!playerName.empty() && !eventName.empty())
		_players[playerName].generatedEvents.insert(eventName);
}

int CampaignData::getMissionRuns(const std::string& playerName, const std::string& name) const
{
	// the players of one faction share its run limits
	int count = 0;
	for (const auto& entry : _players)
	{
		if (!isSameFaction(entry.first, playerName)) continue;
		auto found = entry.second.missionRuns.find(name);
		if (found != entry.second.missionRuns.end()) count += found->second;
	}
	return count;
}

void CampaignData::addMissionRun(const std::string& playerName, const std::string& name)
{
	if (!playerName.empty() && !name.empty()) ++_players[playerName].missionRuns[name];
}

int CampaignData::getOtherPlayersMissionMarkers(const std::string& playerName,
	const std::string& name) const
{
	int count = 0;
	for (const auto& entry : _players)
	{
		if (isSameFaction(entry.first, playerName)) continue;
		auto found = entry.second.missionMarkers.find(name);
		if (found != entry.second.missionMarkers.end()) count += found->second;
	}
	return count;
}

void CampaignData::addMissionMarker(const std::string& playerName, const std::string& name)
{
	if (!playerName.empty() && !name.empty()) ++_players[playerName].missionMarkers[name];
}

void CampaignData::reconcilePlayerNames(const std::vector<std::string>& roster)
{
	std::vector<std::string> stale;
	for (const auto& entry : _players)
		if (std::find(roster.begin(), roster.end(), entry.first) == roster.end())
			stale.push_back(entry.first);
	std::vector<std::string> missing;
	for (const auto& name : roster)
		if (!name.empty() && _players.find(name) == _players.end())
			missing.push_back(name);
	if (stale.empty() || missing.empty())
		return;
	if (stale.size() != 1 || missing.size() != 1)
	{
		Log(LOG_WARNING) << "[separate] " << stale.size() << " profile name(s) are not in the "
			<< "roster and " << missing.size() << " roster name(s) have no profile; "
			<< "no unambiguous mapping, profiles left unchanged";
		return;
	}
	const std::string& from = stale.front();
	const std::string& to = missing.front();
	_players[to] = _players[from];
	_players.erase(from);
	for (std::string& owner : _pendingFactionRechecks)
		if (owner == from) owner = to;
	if (_pendingFactionFinaleOwner == from)
		_pendingFactionFinaleOwner = to;
	Log(LOG_INFO) << "[separate] profile '" << from << "' now belongs to roster name '" << to << "'";
}

void CampaignData::ensurePlayers(const std::vector<std::string>& playerNames)
{
	for (const auto& name : playerNames)
		if (!name.empty())
			_players.emplace(name, PlayerState());
}

void CampaignData::ensurePlayerFunds(const std::vector<std::string>& playerNames,
	const std::vector<int64_t>& legacyFunds)
{
	ensurePlayers(playerNames);
	std::vector<int64_t> initial = legacyFunds;
	if (initial.empty()) initial.push_back(0);
	for (const auto& name : playerNames)
	{
		if (name.empty()) continue;
		std::vector<int64_t>& funds = _players[name].funds;
		if (funds.empty())
		{
			funds = initial;
		}
		else if (funds.size() > initial.size())
		{
			// Schema-2 player worlds could cross a month boundary at different
			// times. Schema 3 has one region/country timeline, and GraphsState
			// indexes those series with the local player's funds-history length.
			// Keep the newest entries (especially the current balance) and align
			// the history with the authoritative world's graph timeline.
			funds.erase(funds.begin(), funds.begin() + (funds.size() - initial.size()));
		}
		else if (funds.size() < initial.size())
		{
			// Extend the unknown older edge only; never change the current balance.
			funds.insert(funds.begin(), initial.size() - funds.size(), funds.front());
		}
	}
}

std::vector<int64_t>* CampaignData::getPlayerFunds(const std::string& playerName)
{
	PlayerState* player = getPlayer(playerName);
	return player ? &player->funds : nullptr;
}

const std::vector<int64_t>* CampaignData::getPlayerFunds(const std::string& playerName) const
{
	const PlayerState* player = getPlayer(playerName);
	return player ? &player->funds : nullptr;
}

void CampaignData::setResearchSharingEnabled(bool enabled)
{
	_researchSharingEnabled = enabled;
	_researchModeKnown = true;
}

bool CampaignData::disableResearch(const std::string& playerName, const std::string& research)
{
	return !playerName.empty() && !research.empty()
		&& _players[playerName].disabledResearch.insert(research).second;
}

bool CampaignData::enableResearch(const std::string& playerName, const std::string& research)
{
	PlayerState* player = getPlayer(playerName);
	return player && player->disabledResearch.erase(research) != 0;
}

bool CampaignData::isResearchDisabled(const std::string& playerName, const std::string& research) const
{
	const PlayerState* player = getPlayer(playerName);
	return player && player->disabledResearch.find(research) != player->disabledResearch.end();
}

void CampaignData::migrateLegacyResearch(const std::vector<std::string>& playerNames,
	const std::vector<std::string>& completedResearch)
{
	if (_loadedFromSave || playerNames.empty() || playerNames.front().empty())
		return;
	ensurePlayers(playerNames);
	for (const auto& research : completedResearch)
		addCompletedResearch(playerNames.front(), research);
	_loadedFromSave = true;
}

CampaignData::PlayerState* CampaignData::getPlayer(const std::string& playerName)
{
	auto it = _players.find(playerName);
	return it == _players.end() ? nullptr : &it->second;
}

const CampaignData::PlayerState* CampaignData::getPlayer(const std::string& playerName) const
{
	auto it = _players.find(playerName);
	return it == _players.end() ? nullptr : &it->second;
}

void CampaignData::setFaction(const std::string& playerName, const std::string& faction)
{
	if (!playerName.empty())
		_players[playerName].faction = faction;
}

void CampaignData::setFactionResearch(const std::string& playerName,
	const std::vector<std::string>& research)
{
	if (playerName.empty()) return;
	PlayerState& player = _players[playerName];
	player.factionResearch.insert(research.begin(), research.end());
}

bool CampaignData::hasFactionResearch(const std::string& playerName,
	const std::string& research) const
{
	const PlayerState* player = getPlayer(playerName);
	return player && player->factionResearch.find(research) != player->factionResearch.end();
}

bool CampaignData::addCompletedResearch(const std::string& playerName, const std::string& research)
{
	return !playerName.empty() && !research.empty()
		&& _players[playerName].completedResearch.insert(research).second;
}

void CampaignData::replaceCompletedResearch(const std::string& playerName,
	const std::set<std::string>& research)
{
	if (!playerName.empty())
		_players[playerName].completedResearch = research;
}

bool CampaignData::removeCompletedResearch(const std::string& playerName, const std::string& research)
{
	PlayerState* player = getPlayer(playerName);
	return player && player->completedResearch.erase(research) != 0;
}

bool CampaignData::completeResearch(const std::string& playerName, const std::string& research)
{
	// Profiles are exclusively the private-research store. Shared Research uses
	// SavedGame::_discovered, exactly like Shared Campaign.
	return addCompletedResearch(playerName, research);
}

bool CampaignData::hasCompletedResearch(const std::string& playerName, const std::string& research) const
{
	const PlayerState* player = getPlayer(playerName);
	return player && player->completedResearch.find(research) != player->completedResearch.end();
}

void CampaignData::setUfopediaRuleStatus(const std::string& playerName,
	const std::string& rule, int status)
{
	if (!playerName.empty() && !rule.empty())
		_players[playerName].ufopediaRuleStatus[rule] = status;
}

bool CampaignData::getUfopediaRuleStatus(const std::string& playerName,
	const std::string& rule, int& status) const
{
	const PlayerState* player = getPlayer(playerName);
	if (!player) return false;
	auto it = player->ufopediaRuleStatus.find(rule);
	if (it == player->ufopediaRuleStatus.end()) return false;
	status = it->second;
	return true;
}

void CampaignData::migrateLegacyUfopediaStatus(
	const std::vector<std::string>& playerNames,
	const std::map<std::string, int>& status)
{
	if (playerNames.empty() || playerNames.front().empty()) return;
	PlayerState& host = _players[playerNames.front()];
	if (host.ufopediaRuleStatus.empty())
		host.ufopediaRuleStatus = status;
}

bool CampaignData::haveDifferentFactions() const
{
	std::string first;
	for (const auto& entry : _players)
		if (!entry.second.faction.empty())
		{
			if (first.empty()) first = entry.second.faction;
			else if (entry.second.faction != first) return true;
		}
	return false;
}

std::string CampaignData::getPlayerFaction(const std::string& playerName) const
{
	const PlayerState* player = getPlayer(playerName);
	return player ? player->faction : std::string();
}

bool CampaignData::isFactionCompleted(const std::string& faction) const
{
	return !faction.empty() && _completedFactions.count(faction) != 0;
}

bool CampaignData::isPlayerFactionCompleted(const std::string& playerName) const
{
	return isFactionCompleted(getPlayerFaction(playerName));
}

void CampaignData::completePlayerFaction(const std::string& playerName)
{
	const std::string faction = getPlayerFaction(playerName);
	if (!faction.empty()) _completedFactions.insert(faction);
}

void CampaignData::queueUnfinishedFactionRechecks(
	const std::vector<std::string>& playerNames)
{
	_pendingFactionRechecks.clear();
	std::set<std::string> queuedFactions;
	for (const std::string& name : playerNames)
	{
		const std::string faction = getPlayerFaction(name);
		if (faction.empty() || isFactionCompleted(faction)
			|| !queuedFactions.insert(faction).second)
			continue;
		_pendingFactionRechecks.push_back(name);
	}
}

bool CampaignData::allPlayerFactionsCompleted(const std::vector<std::string>& playerNames) const
{
	std::set<std::string> required;
	for (const std::string& name : playerNames)
	{
		const std::string faction = getPlayerFaction(name);
		if (!faction.empty()) required.insert(faction);
	}
	if (required.empty()) return false;
	for (const std::string& faction : required)
		if (!isFactionCompleted(faction)) return false;
	return true;
}

std::vector<std::string> CampaignData::monthPlayers(const std::vector<std::string>& playerNames)
{
	std::vector<std::string> valid;
	for (const auto& name : playerNames)
		if (!name.empty() && getPlayer(name) && !isPlayerFactionCompleted(name))
			valid.push_back(name);
	std::vector<std::string> asked;
	for (const std::string& name : _pendingFactionRechecks)
		if (std::find(valid.begin(), valid.end(), name) != valid.end())
			asked.push_back(name);
	const bool waiting = !asked.empty();
	_pendingFactionRechecks.clear();
	for (size_t i = 0; i < valid.size(); ++i)
	{
		const std::string& name = valid[(_missionOwnerCursor + i) % valid.size()];
		if (std::find(asked.begin(), asked.end(), name) == asked.end())
			asked.push_back(name);
	}
	if (!waiting && !valid.empty()) // a finale's month takes no turn in the order
		_missionOwnerCursor = (_missionOwnerCursor + 1) % valid.size();
	return asked;
}

bool CampaignData::isSameFaction(const std::string& playerName, const std::string& otherName) const
{
	if (playerName == otherName) return true;
	const std::string faction = getPlayerFaction(playerName);
	return !faction.empty() && faction == getPlayerFaction(otherName);
}

int CampaignData::getFactionDifficulty(const std::string& playerName, int fallback) const
{
	const PlayerState* player = getPlayer(playerName);
	if (!player) return fallback;
	const std::string prefix = "difficulty:";
	if (player->faction.compare(0, prefix.size(), prefix) != 0) return fallback;
	try
	{
		return std::stoi(player->faction.substr(prefix.size()));
	}
	catch (...)
	{
		return fallback;
	}
}

bool resolveFactionFinalOutcome(Game* game, const std::string& ownerPlayerName,
	bool victory)
{
	if (!game || !game->getSavedGame() || !game->getCoopMod()
		|| !game->getCoopMod()->isSeparateEconomy() || ownerPlayerName.empty())
		return true;
	CampaignData& campaign = game->getSavedGame()->getSeparateCampaign();
	if (!campaign.haveDifferentFactions()) return true;
	// Starting a faction finale is a campaign-wide risk. Preserve the mod's
	// original loseGame behavior if that finale is lost or aborted.
	if (!victory) return true;
	campaign.completePlayerFaction(ownerPlayerName);
	const bool allCompleted = campaign.allPlayerFactionsCompleted(
		game->getSavedGame()->economyPlayers());
	if (!allCompleted)
		campaign.queueUnfinishedFactionRechecks(game->getSavedGame()->economyPlayers());
	return allCompleted;
}

bool factionFinalOutcomeEndsCampaign(Game* game, const std::string& ownerPlayerName,
	bool victory)
{
	if (!game || !game->getSavedGame() || !game->getCoopMod()
		|| !game->getCoopMod()->isSeparateEconomy() || ownerPlayerName.empty())
		return true;
	const CampaignData& campaign = game->getSavedGame()->getSeparateCampaign();
	if (!campaign.haveDifferentFactions() || !victory) return true;
	// allPlayerFactionsCompleted() with the owner's faction counted as done.
	const std::string ownerFaction = campaign.getPlayerFaction(ownerPlayerName);
	bool anyFaction = false;
	for (const std::string& name : game->getSavedGame()->economyPlayers())
	{
		const std::string faction = campaign.getPlayerFaction(name);
		if (faction.empty()) continue;
		anyFaction = true;
		if (faction != ownerFaction && !campaign.isFactionCompleted(faction))
			return false;
	}
	return anyFaction;
}

std::string factionDisplayName(Game* game, const std::string& playerName)
{
	if (!game || !game->getSavedGame()) return playerName;
	const std::string faction = game->getSavedGame()->getSeparateCampaign()
		.getPlayerFaction(playerName);
	const std::string prefix = "difficulty:";
	if (faction.compare(0, prefix.size(), prefix) != 0 || !game->getLanguage())
		return faction.empty() ? playerName : faction;
	static const char* labels[] = {
		"STR_1_BEGINNER", "STR_2_EXPERIENCED", "STR_3_VETERAN",
		"STR_4_GENIUS", "STR_5_SUPERHUMAN"
	};
	const int difficulty = game->getSavedGame()->getSeparateCampaign()
		.getFactionDifficulty(playerName, -1);
	if (difficulty < 0 || difficulty >= static_cast<int>(sizeof(labels) / sizeof(labels[0])))
		return faction;
	return game->getLanguage()->getString(labels[difficulty]);
}

bool allowsFactionScript(Game* game, const std::string& ownerPlayerName)
{
	if (!game || !game->getSavedGame() || !game->getCoopMod()
		|| !game->getCoopMod()->isSeparateEconomy() || ownerPlayerName.empty())
		return true;
	return !game->getSavedGame()->getSeparateCampaign()
		.isPlayerFactionCompleted(ownerPlayerName);
}

}
}
