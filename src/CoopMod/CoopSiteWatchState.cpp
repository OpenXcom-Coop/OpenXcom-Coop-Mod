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
#include "CoopSiteWatchState.h"
#include "connectionTCP.h"
#include "../Engine/Action.h"
#include "../Engine/Game.h"
#include "../Engine/InteractiveSurface.h"
#include "../Engine/Logger.h"
#include "../Engine/Options.h"
#include "../Engine/Screen.h"
#include "../Geoscape/Globe.h"
#include "../Interface/Text.h"
#include "../Interface/TextButton.h"
#include "../Interface/Window.h"
#include "../Menu/MainMenuState.h"

namespace OpenXcom
{

/**
 * Creates the watch screen. Its controls sit where the host's site pick (BuildNewBaseState) has them.
 * @param globe The geoscape's globe.
 */
CoopSiteWatchState::CoopSiteWatchState(Globe *globe) : _globe(globe)
{
	int dx = _game->getScreen()->getDX();
	int dy = _game->getScreen()->getDY();
	_screen = false;

	// Create objects
	_btnRotateLeft = new InteractiveSurface(12, 10, 259 + dx * 2, 176 + dy);
	_btnRotateRight = new InteractiveSurface(12, 10, 283 + dx * 2, 176 + dy);
	_btnRotateUp = new InteractiveSurface(13, 12, 271 + dx * 2, 162 + dy);
	_btnRotateDown = new InteractiveSurface(13, 12, 271 + dx * 2, 187 + dy);
	_btnZoomIn = new InteractiveSurface(23, 23, 295 + dx * 2, 156 + dy);
	_btnZoomOut = new InteractiveSurface(13, 17, 300 + dx * 2, 182 + dy);

	_window = new Window(this, 256, 28, 0, 0);
	_window->setX(dx);
	_window->setDY(0);
	_btnDisconnect = new TextButton(54, 12, 186 + dx, 8);
	_txtTitle = new Text(180, 16, 8 + dx, 6);

	// Set palette
	setInterface("geoscape");

	add(_btnRotateLeft);
	add(_btnRotateRight);
	add(_btnRotateUp);
	add(_btnRotateDown);
	add(_btnZoomIn);
	add(_btnZoomOut);

	add(_window, "genericWindow", "geoscape");
	add(_btnDisconnect, "genericButton2", "geoscape");
	add(_txtTitle, "genericText", "geoscape");

	// Set up objects
	_globe->onMouseClick((ActionHandler)&CoopSiteWatchState::globeClick);

	_btnRotateLeft->onMousePress((ActionHandler)&CoopSiteWatchState::btnRotateLeftPress);
	_btnRotateLeft->onMouseRelease((ActionHandler)&CoopSiteWatchState::btnRotateLeftRelease);
	_btnRotateLeft->onKeyboardPress((ActionHandler)&CoopSiteWatchState::btnRotateLeftPress, Options::keyGeoLeft);
	_btnRotateLeft->onKeyboardRelease((ActionHandler)&CoopSiteWatchState::btnRotateLeftRelease, Options::keyGeoLeft);

	_btnRotateRight->onMousePress((ActionHandler)&CoopSiteWatchState::btnRotateRightPress);
	_btnRotateRight->onMouseRelease((ActionHandler)&CoopSiteWatchState::btnRotateRightRelease);
	_btnRotateRight->onKeyboardPress((ActionHandler)&CoopSiteWatchState::btnRotateRightPress, Options::keyGeoRight);
	_btnRotateRight->onKeyboardRelease((ActionHandler)&CoopSiteWatchState::btnRotateRightRelease, Options::keyGeoRight);

	_btnRotateUp->onMousePress((ActionHandler)&CoopSiteWatchState::btnRotateUpPress);
	_btnRotateUp->onMouseRelease((ActionHandler)&CoopSiteWatchState::btnRotateUpRelease);
	_btnRotateUp->onKeyboardPress((ActionHandler)&CoopSiteWatchState::btnRotateUpPress, Options::keyGeoUp);
	_btnRotateUp->onKeyboardRelease((ActionHandler)&CoopSiteWatchState::btnRotateUpRelease, Options::keyGeoUp);

	_btnRotateDown->onMousePress((ActionHandler)&CoopSiteWatchState::btnRotateDownPress);
	_btnRotateDown->onMouseRelease((ActionHandler)&CoopSiteWatchState::btnRotateDownRelease);
	_btnRotateDown->onKeyboardPress((ActionHandler)&CoopSiteWatchState::btnRotateDownPress, Options::keyGeoDown);
	_btnRotateDown->onKeyboardRelease((ActionHandler)&CoopSiteWatchState::btnRotateDownRelease, Options::keyGeoDown);

	_btnZoomIn->onMouseClick((ActionHandler)&CoopSiteWatchState::btnZoomInLeftClick, SDL_BUTTON_LEFT);
	_btnZoomIn->onMouseClick((ActionHandler)&CoopSiteWatchState::btnZoomInRightClick, SDL_BUTTON_RIGHT);
	_btnZoomIn->onKeyboardPress((ActionHandler)&CoopSiteWatchState::btnZoomInLeftClick, Options::keyGeoZoomIn);

	_btnZoomOut->onMouseClick((ActionHandler)&CoopSiteWatchState::btnZoomOutLeftClick, SDL_BUTTON_LEFT);
	_btnZoomOut->onMouseClick((ActionHandler)&CoopSiteWatchState::btnZoomOutRightClick, SDL_BUTTON_RIGHT);
	_btnZoomOut->onKeyboardPress((ActionHandler)&CoopSiteWatchState::btnZoomOutLeftClick, Options::keyGeoZoomOut);

	// the rotate buttons work in "classic" style, as on the site pick
	_btnRotateLeft->setListButton();
	_btnRotateRight->setListButton();
	_btnRotateUp->setListButton();
	_btnRotateDown->setListButton();

	setWindowBackground(_window, "geoscape");

	_btnDisconnect->setText(tr("STR_COOP_DISCONNECT"));
	_btnDisconnect->onMouseClick((ActionHandler)&CoopSiteWatchState::btnDisconnectClick);

	// on a client the peer is the host: the roster's first seat, else the peer's name from the connection
	std::string host = connectionTCP::seatName(0);
	if (host.empty())
		host = _game->getCoopMod()->getCurrentClientName();
	_txtTitle->setText(tr("STR_COOP_HOST_SELECTING_BASE_SITE").arg(host));
	_txtTitle->setVerticalAlign(ALIGN_MIDDLE);
	_txtTitle->setWordWrap(true);
}

/**
 * Cleans up the watch screen.
 */
CoopSiteWatchState::~CoopSiteWatchState()
{
}

/**
 * Stops the globe and takes its mouse from the geoscape.
 */
void CoopSiteWatchState::init()
{
	State::init();
	_globe->onMouseOver(0);
	_globe->rotateStop();
}

/**
 * Runs the globe rotation timer.
 */
void CoopSiteWatchState::think()
{
	State::think();
	_globe->think();
}

/**
 * Handles the globe.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::handle(Action *action)
{
	State::handle(action);
	_globe->handle(action, this);
}

/**
 * Only the host places the base: a left click on the globe does nothing here. The globe's own handling still turns it
 * on a right click and a drag.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::globeClick(Action *)
{
}

/**
 * Starts rotating the globe to the left.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnRotateLeftPress(Action *)
{
	_globe->rotateLeft();
}

/**
 * Stops rotating the globe to the left.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnRotateLeftRelease(Action *)
{
	_globe->rotateStopLon();
}

/**
 * Starts rotating the globe to the right.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnRotateRightPress(Action *)
{
	_globe->rotateRight();
}

/**
 * Stops rotating the globe to the right.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnRotateRightRelease(Action *)
{
	_globe->rotateStopLon();
}

/**
 * Starts rotating the globe upwards.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnRotateUpPress(Action *)
{
	_globe->rotateUp();
}

/**
 * Stops rotating the globe upwards.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnRotateUpRelease(Action *)
{
	_globe->rotateStopLat();
}

/**
 * Starts rotating the globe downwards.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnRotateDownPress(Action *)
{
	_globe->rotateDown();
}

/**
 * Stops rotating the globe downwards.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnRotateDownRelease(Action *)
{
	_globe->rotateStopLat();
}

/**
 * Zooms into the globe.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnZoomInLeftClick(Action *)
{
	_globe->zoomIn();
}

/**
 * Zooms the globe maximum.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnZoomInRightClick(Action *)
{
	_globe->zoomMax();
}

/**
 * Zooms out of the globe.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnZoomOutLeftClick(Action *)
{
	_globe->zoomOut();
}

/**
 * Zooms the globe minimum.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnZoomOutRightClick(Action *)
{
	_globe->zoomMin();
}

/**
 * Leaves the session for the main menu, as the Disconnect button of the download dialog does. The client teardown in
 * disconnectTCP() usually replaces the stack with the main menu itself. The explicit transition covers the case where
 * it does not. This screen is never popped: the stack it was on is gone.
 * @param action Pointer to an action.
 */
void CoopSiteWatchState::btnDisconnectClick(Action *)
{
	Log(LOG_INFO) << "[coop-shared] the second player left while the host placed the first base";
	_game->getCoopMod()->disconnectTCP();
	if (_game->getStates().empty()
		|| (dynamic_cast<MainMenuState*>(_game->getStates().back()) == nullptr
			&& dynamic_cast<GoToMainMenuState*>(_game->getStates().back()) == nullptr))
	{
		_game->setState(new GoToMainMenuState(false));
	}
}

/**
 * Moves the controls when the screen size changes, as the site pick does: the strip stays at the top.
 * @param dX delta of X;
 * @param dY delta of Y;
 */
void CoopSiteWatchState::resize(int &dX, int &dY)
{
	for (auto* surface : _surfaces)
	{
		surface->setX(surface->getX() + dX / 2);
		if (surface != _window && surface != _btnDisconnect && surface != _txtTitle)
		{
			surface->setY(surface->getY() + dY / 2);
		}
	}
}

}
