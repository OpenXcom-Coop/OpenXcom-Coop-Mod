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
#include <string>
#include <utility>
#include <SDL.h>
#include "LocalizedText.h"
#include "../CoopMod/CoopPlayerColours.h"

namespace OpenXcom
{

class Game;
class Surface;
class InteractiveSurface;
class Window;
class Action;
class SavedBattleGame;
class RuleInterface;
class Sound;
class Base;
class Soldier;
class BaseFacility;
class RuleBaseFacility;

enum SoldierGender : char;

/**
 * A game state that receives user input and reacts accordingly.
 * Game states typically represent a whole window or screen that
 * the user interacts with, making the game... well, interactive.
 * They automatically handle child elements used to transmit
 * information from/to the user, and are linked to the core game
 * engine which manages them.
 */
class State
{
	friend class Timer;

protected:
	static Game *_game;
	std::vector<Surface*> _surfaces;
	std::vector<Surface*> _surfacesOwned;
	bool _screen;
	bool _soundPlayed;
	InteractiveSurface *_modal;
	RuleInterface *_ruleInterface;
	RuleInterface *_ruleInterfaceParent;
	const Sound* _customSound;

	SDL_Color _palette[256];
	Uint8 _cursorColor;
	/// Each co-op player's colors on this state's palette, lightest first: the cursor uses them while a co-op
	/// session is live, a partner's marks always.
	Uint8 _playerShades[CoopPlayerColours::SEATS][CoopPlayerColours::SHADES];
	bool _isUDPconnection = false;
  public:
	/// Creates a new state linked to a game.
	State();
	/// Cleans up the state.
	virtual ~State();
	/// Set interface rules.
	void setInterface(const std::string &s, bool alterPal = false, SavedBattleGame *battleGame = 0);
	/// Gets the battle to take a palette from, but only when really in the battlescape.
	SavedBattleGame *battlePaletteSource(bool inBattlescape) const;
	/// Set window background.
	void setWindowBackground(Window *window, const std::string &s);
	/// Set window background by image name (instead of by interface name).
	void setWindowBackgroundImage(Window* window, const std::string& bgImageName);
	/// Add a optional child element but it will not be displayed.
	template<typename T>
	T* preAdd(T *surface)
	{
		static_assert(std::is_base_of_v<Surface, T>, "Type need to be surface");
		preAdd(static_cast<Surface*>(surface));
		return surface;
	}
	/// Add a optional child element but it will not be displayed.
	void preAdd(Surface *surface);
	/// Adds a child element to the state.
	void add(Surface *surface);
	/// Adds a child element to the state.
	void add(Surface *surface, const std::string &id, const std::string &category, Surface *parent = 0);
	/// Gets the state's child surfaces (test/introspection support).
	const std::vector<Surface*>& getSurfaces() const { return _surfaces; }
	/// Gets whether the state is a full-screen.
	bool isScreen() const;
	/// Toggles whether the state is a full-screen.
	void toggleScreen();
	/// Initializes the state.
	virtual void init();
	/// Handles any events.
	virtual void handle(Action *action);
	/// Runs state functionality every cycle.
	virtual void think();
	/// coop: true when this screen shows a base that is gone from the live base list (the other player
	/// removed it, or a world reload replaced it), or an object of that base that is gone (a craft, a facility, a running
	/// production or research project, a soldier). Game::coopCloseGoneBaseHolders then closes it before it reads that object again.
	virtual bool coopHoldsGoneBase() const { return false; }
	/// coop: closes this screen for coopHoldsGoneBase (a plain pop; a screen with a close-time step overrides it).
	virtual void coopCloseGoneBase();
	/// coop: in a co-op world, @a base is not in the live base list (pointers compared, never dereferenced); null: never.
	static bool coopBaseGone(const Base *base);
	/// coop: coopBaseGone for any base of a list.
	static bool coopBasesGone(const std::vector<Base*> &bases);
	/// coop: in a co-op world, the craft @a id (type and number) is not at @a base (which is alive). Else @a index is put back on
	/// its place in the craft list, which moves when an earlier craft leaves the base.
	static bool coopCraftGone(const Base *base, const std::pair<std::string, int> &id, size_t &index);
	/// coop: coopCraftGone for the soldier with the number @a id (below 0: no soldier shown yet, never gone). No @a base: the
	/// soldier is one of the dead (the memorial).
	static bool coopSoldierGone(Base *base, int id, size_t &index);
	/// coop: the same for a screen that keeps the soldier itself: @a soldier is put on the object that has the number now.
	static bool coopSoldierGone(Base *base, int id, Soldier *&soldier);
	/// coop: in a co-op world, @a facility of the type @a rule is not at @a base (which is alive); null: never.
	static bool coopFacilityGone(Base *base, const BaseFacility *facility, const RuleBaseFacility *rule);
	/// Blits the state to the screen.
	virtual void blit();
	/// Hides all the state surfaces.
	void hideAll();
	/// Shows all the state surfaces.
	void showAll();
	/// Resets all the state surfaces.
	void resetAll();
	/// Get the localized text.
	LocalizedText tr(const std::string &id) const;
	/// Get the localized text.
	LocalizedText trAlt(const std::string &id, int alt) const;
	/// Get the localized text.
	LocalizedText tr(const std::string &id, unsigned n) const;
	/// Get the localized text.
	LocalizedText tr(const std::string &id, SoldierGender gender) const;
	/// redraw all the text-type surfaces.
	void redrawText();
	/// does the state only have one text list (to scroll)?
	bool hasOnlyOneScrollableTextList() const;
	/// center all surfaces relative to the screen.
	void centerAllSurfaces();
	/// lower all surfaces by half the screen height.
	void lowerAllSurfaces();
	/// switch the colours to use the battlescape palette.
	void applyBattlescapeTheme(const std::string& category);
	/// Sets game object pointer
	static void setGamePtr(Game* game);
	/// Sets a modal surface.
	void setModal(InteractiveSurface *surface);

	/// Changes a set of colors on the state's 8bpp palette.
	void setStatePalette(const SDL_Color *colors, int firstcolor = 0, int ncolors = 256);
	/// Changes a set of colors on the state's 8bpp palette of helper surfaces.
	void setModPalette();

	/// Changes the state's 8bpp palette with certain resources.
	void setStandardPalette(const std::string &palette, int backpals = -1);
	/// Changes the state's 8bpp palette with certain resources.
	void setCustomPalette(SDL_Color *colors, const std::string &cursorPalette);

	/// Gets the state's 8bpp palette.
	SDL_Color *getPalette();
	/// Gets a co-op player's colors on the state's palette.
	bool getPlayerShades(int seat, Uint8 shades[CoopPlayerColours::SHADES]) const;

	/// Let the state know the window has been resized.
	virtual void resize(int &dX, int &dY);
	/// Re-orients all the surfaces in the state.
	virtual void recenter(int dX, int dY);

	/// Gets cursor X coordinate.
	int getCursorX() const;
	/// Gets cursor Y coordinate.
	int getCursorY() const;
};

}
