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
#include <vector>
#include "../Engine/State.h"

namespace OpenXcom
{

class Base;
class Craft;
class Mod;
class TextButton;
class Window;
class Text;
class TextList;
class RuleCraftWeapon;

/**
 * Select Armament window for
 * changing the weapon equipped on a craft.
 */
class CraftWeaponsState : public State
{
private:
	Base *_base;
	bool coopHoldsGoneBase() const override { size_t place = 0; return coopBaseGone(_base) || coopCraftGone(_base, _coopCraft, place); } // coop
	Craft *_craft;
	std::pair<std::string, int> _coopCraft; // coop: the type and number of this screen's craft
	size_t _weapon;

	TextButton *_btnCancel;
	Window *_window;
	Text *_txtTitle, *_txtArmament, *_txtQuantity, *_txtAmmunition, *_txtCurrentWeapon;
	TextList *_lstWeapons;
	std::vector<RuleCraftWeapon*> _weapons;
	/// SHARED: mount @a selRule (0 = dismount) in this slot -
	/// routes craft_rearm in SHARED, mutates the shared stores locally in SEPARATE.
	void equipSelectedWeapon(RuleCraftWeapon* selRule);
public:
	/// Creates the Craft Weapons state.
	CraftWeaponsState(Base *base, size_t craft, size_t weapon);
	/// Cleans up the Craft Weapons state.
	~CraftWeaponsState();
	/// Handler for clicking the Cancel button.
	void btnCancelClick(Action *action);
	/// Handler for clicking the Weapons list.
	void lstWeaponsClick(Action *action);
	/// Handler for middle clicking the Weapons list.
	void lstWeaponsMiddleClick(Action *action);
	/// Pure capacity gate, shared by the UI click handler and the SHARED host validator
	/// (issue #121): returns "" if mounting @a refWeapon (nullptr = dismount) in place of
	/// @a currWeapon (nullptr = empty slot) keeps @a craft within all four capacity limits,
	/// else the STR_ error id the client shows. Host and client run identical math so the
	/// host can re-check a request whose (possibly stale) replica gate already passed.
	static std::string equipCapacityError(Mod *mod, Craft *craft,
		const RuleCraftWeapon *refWeapon, const RuleCraftWeapon *currWeapon);
	/// Harness: drive the real weapon-mount store path for one type.
	/// Returns false only when @a weaponType is not a mountable armament here. With
	/// @a bypassGate false the client capacity gate runs first and, if it blocks, fills
	/// @a blockedBy with its STR_ error and leaves the mount unmade; bypassGate models a
	/// stale replica whose gate passed, letting the request reach the host un-gated.
	bool harnessEquip(const std::string& weaponType, bool bypassGate, std::string& blockedBy);
};

}
