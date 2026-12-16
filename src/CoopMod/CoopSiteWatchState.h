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
#include "../Engine/State.h"

namespace OpenXcom
{

class Globe;
class InteractiveSurface;
class Window;
class Text;
class TextButton;
class TextEdit;

/**
 * The second player's screen while the host places the first base of a new Shared campaign. It sits over this
 * player's own geoscape, which holds the host's world, as the host's site pick (BuildNewBaseState) sits over the
 * host's: the same 256 x 28 strip at the top-left, reading "<host> is selecting a site for the new base", with a
 * Disconnect button where the host's Cancel button is. The globe turns and zooms as on the host's site pick, but a
 * click on it places nothing, and the geoscape's own buttons under this screen do nothing. The finished world the host
 * streams once the base is named replaces this screen with the rest of the stack.
 *
 * It follows the host's steps (CoopSharedStart::hostPlacement): on the site pick the host's base radar circles follow
 * the host's mouse over the planet, with the globe's radar lines on while this screen is open, as on the host's own
 * site pick; while the host names the base the same base name pop-up shows over this globe (CoopBaseNameWatchState),
 * the circles on the site the host picked; while the host builds the base (the custom initial base option) the strip
 * reads "<host> is building the base".
 */
class CoopSiteWatchState : public State
{
private:
	Globe *_globe;
	InteractiveSurface *_btnRotateLeft, *_btnRotateRight, *_btnRotateUp, *_btnRotateDown, *_btnZoomIn, *_btnZoomOut;
	Window *_window;
	Text *_txtTitle;
	TextButton *_btnDisconnect;
	bool _oldRadarLines;
	bool _building;
	bool _hoverOn;
	double _hoverLon, _hoverLat;
	/// The host's name, as the strip shows it.
	std::string hostName() const;
	/// Shows the host's step: the strip's text, the base radar circles and the base name pop-up.
	void follow();
	/// Puts the new base's radar circles on the globe at a planet point, or takes them off.
	void setHover(bool on, double lon, double lat);
public:
	/// Creates the watch screen over the geoscape's globe.
	CoopSiteWatchState(Globe *globe);
	/// Cleans up the watch screen.
	~CoopSiteWatchState();
	/// Takes the globe's mouse from the geoscape.
	void init() override;
	/// Runs the globe's rotation.
	void think() override;
	/// Hands the mouse to the globe too.
	void handle(Action *action) override;
	/// A click on the globe places nothing: only the host places the base.
	void globeClick(Action *action);
	/// Handler for pressing the Rotate Left arrow.
	void btnRotateLeftPress(Action *action);
	/// Handler for releasing the Rotate Left arrow.
	void btnRotateLeftRelease(Action *action);
	/// Handler for pressing the Rotate Right arrow.
	void btnRotateRightPress(Action *action);
	/// Handler for releasing the Rotate Right arrow.
	void btnRotateRightRelease(Action *action);
	/// Handler for pressing the Rotate Up arrow.
	void btnRotateUpPress(Action *action);
	/// Handler for releasing the Rotate Up arrow.
	void btnRotateUpRelease(Action *action);
	/// Handler for pressing the Rotate Down arrow.
	void btnRotateDownPress(Action *action);
	/// Handler for releasing the Rotate Down arrow.
	void btnRotateDownRelease(Action *action);
	/// Handler for left-clicking the Zoom In icon.
	void btnZoomInLeftClick(Action *action);
	/// Handler for right-clicking the Zoom In icon.
	void btnZoomInRightClick(Action *action);
	/// Handler for left-clicking the Zoom Out icon.
	void btnZoomOutLeftClick(Action *action);
	/// Handler for right-clicking the Zoom Out icon.
	void btnZoomOutRightClick(Action *action);
	/// Handler for clicking the Disconnect button: leaves the session for the main menu.
	void btnDisconnectClick(Action *action);
	/// Hands a mouse action to the Disconnect button alone, for the base name pop-up over this screen.
	void handleDisconnect(Action *action);
	/// Moves the controls when the screen size changes.
	void resize(int &dX, int &dY) override;
};

/**
 * The host's base name pop-up as the second player sees it while the host names the first base of a new Shared
 * campaign: the window, title and name field of the host's own (BaseNameState), the field showing what the host has
 * typed so far, with no OK button. Nothing on it takes input: only the host names the base. The strip's Disconnect
 * under it still takes a click, so the second player can leave at any moment. It closes when the host has confirmed
 * the name.
 */
class CoopBaseNameWatchState : public State
{
private:
	CoopSiteWatchState *_watch;
	Window *_window;
	Text *_txtTitle;
	TextEdit *_edtName;
public:
	/// Creates the pop-up with the host's name so far, over the watch screen.
	CoopBaseNameWatchState(CoopSiteWatchState *watch);
	/// Cleans up the pop-up.
	~CoopBaseNameWatchState();
	/// Shows the host's newest text, and closes once the host has confirmed the name.
	void think() override;
	/// Takes no input of its own; a click on the strip's Disconnect goes through.
	void handle(Action *action) override;
};

}
