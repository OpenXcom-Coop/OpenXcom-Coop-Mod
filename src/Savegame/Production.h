#pragma once
/*
 * Copyright 2010-2016 OpenXcom Developers.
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
#include "../Engine/Yaml.h"

namespace OpenXcom
{

class RuleManufacture;
class Base;
class SavedGame;
class Language;
class Mod;
enum productionProgress_e { PROGRESS_NOT_COMPLETE, PROGRESS_COMPLETE, PROGRESS_NOT_ENOUGH_MONEY, PROGRESS_NOT_ENOUGH_MATERIALS, PROGRESS_NOT_ENOUGH_LIVING_SPACE, PROGRESS_MAX, PROGRESS_CONSTRUCTION };

class Production
{
public:
	Production (const RuleManufacture * rules, int amount);
	int getAmountTotal() const;
	void setAmountTotal (int);
	bool getInfiniteAmount() const;
	void setInfiniteAmount (bool);
	int getTimeSpent() const;
	void setTimeSpent (int);
	bool isQueuedOnly() const;
	int getAmountProduced() const;
	int getAssignedEngineers() const;
	void setAssignedEngineers (int);
	bool getSellItems() const;
	void setSellItems (bool);
	bool isFallback() const { return _isFallback; }
	void setFallback(bool newValue) { _isFallback = newValue; }
	productionProgress_e step(Base * b, SavedGame * g, const Mod *m, Language *lang);
	const RuleManufacture * getRules() const;
	void startItem(Base * b, SavedGame * g, const Mod *m) const;
	void refundItem(Base * b, SavedGame * g, const Mod *m) const;
	void save(YAML::YamlNodeWriter writer) const;
	void load(const YAML::YamlNodeReader& reader);
	const std::map<std::string, int> &getRandomProductionInfo() const { return _randomProductionInfo; }
	int getCoopStarterSeat() const { return _coopStarterSeat; } // coop
	void setCoopStarterSeat(int seat) { _coopStarterSeat = seat; } // coop
	void setRandomProductionInfo(const std::map<std::string, int> &info) { _randomProductionInfo = info; } // coop: the SHARED replica adopts the host's list
	/// coop: ids of the crafts this production built in this session, in order.
	/// The host sends them with the finished production so a replica builds the
	/// same crafts instead of minting its own ids. Not saved: a resumed replica
	/// already holds every craft built before the save.
	const std::vector<int> &getCoopBuiltCraftIds() const { return _coopBuiltCraftIds; }
	/// coop: ids of the soldiers this production spawned (spawnedPersonType) in
	/// this session, in order, so the host can send a replica those soldiers.
	const std::vector<int> &getCoopSpawnedSoldierIds() const { return _coopSpawnedSoldierIds; }
	/// coop: the items a manufacture with random outputs put into the stores or on the way (type, count) in this
	/// session, in order, fixed outputs included and sold ones not, so the host can send a replica what each step made.
	const std::vector<std::pair<std::string, int> > &getCoopMadeItems() const { return _coopMadeItems; }
private:
	std::vector<int> _coopBuiltCraftIds;
	std::vector<int> _coopSpawnedSoldierIds;
	std::vector<std::pair<std::string, int> > _coopMadeItems;
	const RuleManufacture * _rules;
	int _amount;
	bool _infinite;
	int _timeSpent;
	int _engineers;
	bool _sell;
	bool _isFallback;
	std::map<std::string, int> _randomProductionInfo;
	int _coopStarterSeat = -1; // coop: the seat that started this production (SHARED), -1 unknown
	bool haveEnoughMoneyForOneMoreUnit(SavedGame * g) const;
	bool haveEnoughLivingSpaceForOneMoreUnit(Base * b);
	bool haveEnoughMaterialsForOneMoreUnit(Base * b, const Mod *m) const;
};

}
