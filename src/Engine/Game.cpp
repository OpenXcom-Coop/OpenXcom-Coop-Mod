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
#include "Game.h"
#include "../Savegame/BattleUnit.h"
#include "../resource.h"
#include <algorithm>
#include <cmath>
#include <set>
#include <sstream>
#include <typeinfo>
#include <SDL_mixer.h>
#include "State.h"
#include "Screen.h"
#include "Sound.h"
#include "Music.h"
#include "Language.h"
#include "Logger.h"
#include "../Interface/Cursor.h"
#include "../Interface/FpsCounter.h"
#include "../Mod/Mod.h"
#include "../Savegame/SavedGame.h"
#include "../Savegame/Base.h"
#include "../Savegame/BaseFacility.h"
#include "../Savegame/Craft.h"
#include "../Savegame/Soldier.h"
#include "../Savegame/SavedBattleGame.h"
#include "Action.h"
#include "Exception.h"
#include "Options.h"
#include "CrossPlatform.h"
#include "FileMap.h"
#include "Unicode.h"
#include "../Ufopaedia/UfopaediaStartState.h"
#include "../Menu/NotesState.h"
#include "../Geoscape/GeoscapeState.h"
#include "../Menu/TestState.h"
#include "../fallthrough.h"

#include "../CoopMod/CrashHandler.h" // coop
#include "../CoopMod/SharedEcon.h" // coop: the report context
#include "../CoopMod/GiftSoldierMenu.h" // coop
#include "../CoopMod/TestServer.h" // coop test automation
#include "../CoopMod/CoopReport.h" // coop: the corner notice of desync and crash reports
#include "../CoopMod/CoopFeedback.h" // coop: bug reports and feature requests
#include "../CoopMod/CoopPlayerColours.h" // coop: the player's own cursor colour
#include "../CoopMod/CoopArbiter.h" // coop: the covered-battle driver
#include "../CoopMod/CoopAlienView.h" // coop: the alien player's view (notes closed)
#include "../CoopMod/connectionUDP/connection_udp_glue.h" // coop UDP transport (shutdown)
#include "../CoopMod/connectionUDP/connection_rendezvous_glue.h" // coop: public rooms (shutdown)
#include "../CoopMod/connectionUDP/connection_lan_discovery.h" // coop: public rooms (shutdown)
#include "../Interface/TextEdit.h" // coop: a chat key that types a character goes to a focused text field
#include "../CoopMod/CoopTextArea.h" // coop: so does the text box of a bug report

namespace OpenXcom
{

const double Game::VOLUME_GRADIENT = 10.0;

// coop: is the player typing into a text field of this state (a base name, a save name, a search, a bug report)?
static bool coopTextFieldFocused(State* state)
{
	if (!state)
		return false;
	for (Surface* surface : state->getSurfaces())
	{
		TextEdit* edit = dynamic_cast<TextEdit*>(surface);
		if (edit && edit->isFocused() && edit->getVisible())
			return true;
		CoopTextArea* area = dynamic_cast<CoopTextArea*>(surface);
		if (area && area->isFocused() && area->getVisible())
			return true;
	}
	return false;
}

/**
 * Starts up all the SDL subsystems,
 * creates the display screen and sets up the cursor.
 * @param title Title of the game window.
 */
Game::Game(const std::string &title) : _screen(0), _cursor(0), _lang(0), _save(0), _mod(0), _quit(false), _init(false), _update(false),  _mouseActive(true), _timeUntilNextFrame(0),
	_ctrl(false), _alt(false), _shift(false), _rmb(false), _mmb(false), _scrollStep(1)
{
	Options::reload = false;
	Options::mute = false;

	// start a host on another thread
	// coop
	_tcpConnection = new connectionTCP(this);

	_tcpConnection->createLoopdataThread();

	// Initialize SDL
	if (SDL_Init(SDL_INIT_VIDEO) < 0)
	{
		Log(LOG_ERROR) << SDL_GetError();
		Log(LOG_WARNING) << "No video detected, quit.";
		throw Exception(SDL_GetError());
	}
	Log(LOG_INFO) << "SDL initialized successfully.";

	// Initialize SDL_mixer
	initAudio();

	// trap the mouse inside the window
	SDL_WM_GrabInput(Options::captureMouse);

	// Set the window icon
	CrossPlatform::setWindowIcon(IDI_ICON1, "openxcom.png");

	// Set the window caption
	SDL_WM_SetCaption(title.c_str(), 0);

	// Set up unicode
	SDL_EnableUNICODE(1);
	Unicode::getUtf8Locale();

	// Create display
	_screen = new Screen();

	// Create cursor
	_cursor = new Cursor(9, 13);

	// Create invisible hardware cursor to workaround bug with absolute positioning pointing devices
	SDL_ShowCursor(SDL_ENABLE);
	Uint8 cursor = 0;
	SDL_SetCursor(SDL_CreateCursor(&cursor, &cursor, 1,1,0,0));

	// Create fps counter
	_fpsCounter = new FpsCounter(15, 5, 0, 0);

	// Create blank language
	_lang = new Language();

	_timeOfLastFrame = 0;
}

/**
 * Deletes the display screen, cursor, states and shuts down all the SDL subsystems.
 */
Game::~Game()
{
	TestServer::instance().stop();
	stopUdpPeer();
	// A host may quit with its room still open: take it off the list, and stop the thread that answers searches on the
	// local network, which would abort the exit. For good, because another thread may be opening a room right now. An
	// unreachable service holds the exit for 2 s at most.
	endLanDiscoveryHost();
	cancelRendezvousOperations(2000);

	// Stop the co-op worker threads before the states, the saved game and SDL
	// they use are torn down. Nothing deletes _tcpConnection, so its destructor,
	// which used to be the only place that stopped them, never ran: the data
	// loop and the TCP host/client threads kept calling SDL through SDL_Quit()
	// and exit(), and on Linux the host could crash on quit.
	if (_tcpConnection)
	{
		const std::string left = _tcpConnection->stopWorkerThreads(2000);
		if (!left.empty())
			Log(LOG_WARNING) << "[coop-shutdown] worker threads did not stop in time: " << left;
	}

	Sound::stop();
	Music::stop();

	for (auto* state : _states)
	{
		delete state;
	}

	SDL_FreeCursor(SDL_GetCursor());

	delete _cursor;
	delete _lang;
	delete _save;
	delete _mod;
	delete _screen;
	delete _fpsCounter;

	Mix_CloseAudio();

	// The co-op worker threads must be gone before SDL is: they call SDL and
	// SDL_net. The shutdown regression test reads this line.
	if (_tcpConnection)
	{
		const std::string running = _tcpConnection->runningWorkerThreads();
		Log(LOG_INFO) << "[coop-shutdown] worker threads running at SDL_Quit: " << (running.empty() ? "none" : running);
	}

	SDL_Quit();
}

/**
 * The state machine takes care of passing all the events from SDL to the
 * active state, running any code within and blitting all the states and
 * cursor to the screen. This is run indefinitely until the game quits.
 */
void Game::run()
{
	enum ApplicationState { RUNNING = 0, SLOWED = 1, PAUSED = 2 } runningState = RUNNING;
	static const ApplicationState kbFocusRun[4] = { RUNNING, RUNNING, SLOWED, PAUSED };
	static const ApplicationState stateRun[4] = { SLOWED, PAUSED, PAUSED, PAUSED };
	// this will avoid processing SDL's resize event on startup, workaround for the heap allocation error it causes.
	bool startupEvent = Options::allowResize;
	Uint32 lastMouseMoveEvent = 0;
	Sint16 xrel = 0;
	Sint16 yrel = 0;
	SDLKey chatClosedByKey = SDLK_UNKNOWN; // coop: its release is swallowed too
	Uint8 chatClosedByButton = 0; // coop: the mouse button whose press closed the chat; its release is swallowed too
	std::set<SDLKey> keysBelow; // coop: the keys whose press reached the screen: their release does too, also with the chat open
	Uint32 buttonsBelow = 0; // coop: the same for the mouse buttons (SDL_BUTTON masks)

	// coop test automation (active only with OXC_TEST_PORT set)
	TestServer::instance().startFromEnvironment(this);

	while (!_quit)
	{

		// coop test automation command pump
		TestServer::instance().pump();

		// coop tasks
		try
		{
			if (_tcpConnection)
			{

				_tcpConnection->updateCoopTask();
			}
		}
		catch (const std::exception& e)
		{
			// Build shared message
			std::string msg = std::string("Exception in updateCoopTask: ") + e.what();

			DebugLog((msg + "\n").c_str());
			CRASH_LOG(msg);
		}
		catch (...)
		{
			std::string msg = "Unknown non-std::exception thrown in updateCoopTask";

			DebugLog((msg + "\n").c_str());
			CRASH_LOG(msg);
		}

		// coop: a removal the drain above applied closes the screens that still show that base, before
		// any of them runs init(), handle() or think()
		coopCloseGoneBaseHolders();

		// Clean up states
		while (!_deleted.empty())
		{
			delete _deleted.back();
			_deleted.pop_back();
		}

		// Initialize active state
		if (!_init)
		{
			_init = true;
			_states.back()->init();

			// Unpress buttons
			_states.back()->resetAll();

			// Refresh mouse position
			SDL_Event ev;
			int x, y;
			SDL_GetMouseState(&x, &y);
			ev.type = SDL_MOUSEMOTION;
			ev.motion.x = x;
			ev.motion.y = y;
			Action action = Action(&ev, _screen->getXScale(), _screen->getYScale(), _screen->getCursorTopBlackBand(), _screen->getCursorLeftBlackBand());
			_states.back()->handle(&action);
		}

		// Process events
		while (SDL_PollEvent(&_event))
		{
			if (CrossPlatform::isQuitShortcut(_event))
				_event.type = SDL_QUIT;
			switch (_event.type)
			{
				case SDL_QUIT:
					quit();
					break;
				case SDL_ACTIVEEVENT:
					// An event other than SDL_APPMOUSEFOCUS change happened.
					if (reinterpret_cast<SDL_ActiveEvent*>(&_event)->state & ~SDL_APPMOUSEFOCUS)
					{
						Uint8 currentState = SDL_GetAppState();
						// Game is minimized
						if (!(currentState & SDL_APPACTIVE))
						{
							runningState = stateRun[Options::pauseMode];
							if (Options::backgroundMute)
							{
								setVolume(0, 0, 0);
							}
						}
						// Game is not minimized but has no keyboard focus.
						else if (!(currentState & SDL_APPINPUTFOCUS))
						{
							runningState = kbFocusRun[Options::pauseMode];
							if (Options::backgroundMute)
							{
								setVolume(0, 0, 0);
							}
						}
						// Game has keyboard focus.
						else
						{
							runningState = RUNNING;
							if (Options::backgroundMute)
							{
								setVolume(Options::soundVolume, Options::musicVolume, Options::uiVolume);
							}
						}
					}
					break;
				case SDL_VIDEORESIZE:
					if (Options::allowResize)
					{
						if (!startupEvent)
						{
							Options::newDisplayWidth = Options::displayWidth = std::max(Screen::ORIGINAL_WIDTH, _event.resize.w);
							Options::newDisplayHeight = Options::displayHeight = std::max(Screen::ORIGINAL_HEIGHT, _event.resize.h);
							int dX = 0, dY = 0;
							Screen::updateScale(Options::battlescapeScale, Options::baseXBattlescape, Options::baseYBattlescape, false);
							Screen::updateScale(Options::geoscapeScale, Options::baseXGeoscape, Options::baseYGeoscape, false);
							for (auto* state : _states)
							{
								state->resize(dX, dY);
							}
							_screen->resetDisplay();
						}
						else
						{
							startupEvent = false;
						}
					}
					break;
				case SDL_MOUSEMOTION:
					if (Options::oxceThrottleMouseMoveEvent > 0)
					{
						Uint32 last = SDL_GetTicks();
						if (0 == lastMouseMoveEvent)
						{
							lastMouseMoveEvent = last;
						}
						if (last - lastMouseMoveEvent < (Uint32)Options::oxceThrottleMouseMoveEvent)
						{
							xrel += _event.motion.xrel;
							yrel += _event.motion.yrel;
							continue;
						}
						lastMouseMoveEvent = 0;
						_event.motion.xrel += std::exchange(xrel, 0);
						_event.motion.yrel += std::exchange(yrel, 0);
					}
					FALLTHROUGH;
				case SDL_MOUSEBUTTONDOWN:
				case SDL_MOUSEBUTTONUP:
					// Skip mouse events if they're disabled
					if (!_mouseActive) continue;
					// re-gain focus on mouse-over or keypress.
					runningState = RUNNING;
					// Go on, feed the event to others
					FALLTHROUGH;
				default:

					// coop: screenshot mode takes the screenshot key, and the rest of that press, before anything sees it
					if (CoopFeedback::handleShotKey(this, _event))
					{
						break;
					}
					Action action = Action(&_event, _screen->getXScale(), _screen->getYScale(), _screen->getCursorTopBlackBand(), _screen->getCursorLeftBlackBand());
					_screen->handle(&action);
					_cursor->handle(&action);
					_fpsCounter->handle(&action);
					// coop: a click on the report corner notice opens the report window (not with the chat open)
					if (!(_tcpConnection->getChatMenu() && _tcpConnection->getChatMenu()->isActive())
						&& CoopReport::handleNotice(this, &action))
					{
						break;
					}
					// coop
					// the release of the key that closed the chat: the screen below never saw its press
					if (_event.type == SDL_KEYUP && chatClosedByKey != SDLK_UNKNOWN && _event.key.keysym.sym == chatClosedByKey)
					{
						chatClosedByKey = SDLK_UNKNOWN;
						break;
					}
					// the release of the click that closed the chat
					if (_event.type == SDL_MOUSEBUTTONUP && chatClosedByButton != 0 && _event.button.button == chatClosedByButton)
					{
						chatClosedByButton = 0;
						break;
					}
					if (_tcpConnection->getChatMenu() && _tcpConnection->getChatMenu()->isActive())
					{
						// while the chat is open no click reaches the screen below. A click outside the chat window
						// (left, middle or right button; not the wheel) closes it. A button that went down before the chat
						// opened is still let go on that screen: the globe turns while its arrow is held down.
						if (_event.type == SDL_MOUSEBUTTONDOWN || _event.type == SDL_MOUSEBUTTONUP)
						{
							if (_event.type == SDL_MOUSEBUTTONDOWN && _event.button.button <= SDL_BUTTON_RIGHT)
							{
								const double x = (_event.button.x - _screen->getCursorLeftBlackBand()) / _screen->getXScale();
								const double y = (_event.button.y - _screen->getCursorTopBlackBand()) / _screen->getYScale();
								if (!_tcpConnection->getChatMenu()->containsPoint(x, y))
								{
									_tcpConnection->getChatMenu()->setActive(false);
									chatClosedByButton = _event.button.button;
								}
							}
							else if (_event.type == SDL_MOUSEBUTTONUP && (buttonsBelow & SDL_BUTTON(_event.button.button)))
							{
								buttonsBelow &= ~SDL_BUTTON(_event.button.button);
								_states.back()->handle(&action);
							}
							break;
						}
						if (_event.type == SDL_KEYDOWN)
						{
							// Escape closes the chat. So does the chat key when it types no character (F8, say).
							// A chat key that types a character (the default Y, numpad 1 with Num Lock on) is typed
							// into the chat's input box, which has the keyboard while the chat is open.
							const SDLKey sym = _event.key.keysym.sym;
							if (sym == SDLK_ESCAPE || (sym == Options::keyChat && _event.key.keysym.unicode < 32))
							{
								_tcpConnection->getChatMenu()->setActive(false);
								chatClosedByKey = sym;
							}
							else
							{
								// All chat key inputs are handled in handleEvent
								_tcpConnection->getChatMenu()->handleEvent(_event);
							}
						}
						// while the chat is open every key is the chat's: none reaches the screen below, so typed
						// text cannot fire a hotkey there (Escape, number keys, any key that closes a screen). Only the
						// release of a key that went down before the chat opened does: the globe and the battle map move
						// until they see it.
						if (_event.type == SDL_KEYDOWN || _event.type == SDL_KEYUP)
						{
							if (_event.type == SDL_KEYUP && keysBelow.erase(_event.key.keysym.sym) != 0)
							{
								_states.back()->handle(&action);
							}
							break;
						}
					}
					else
					{


						if (action.getDetails()->type == SDL_KEYDOWN)
						{

							// coop
							// Give one of this machine's soldiers to another player. Ownership,
							// rather than the active turn, controls access so both peers may gift
							// different soldiers at the same time. While a text field has focus the
							// key goes to the field (keypad 2 types "2" with Num Lock on).
							if (_event.key.keysym.sym == Options::giveUnit
								&& _tcpConnection->getCoopStatic() == true
								&& _tcpConnection->getCoopGamemode() != 2
								&& _tcpConnection->getCoopGamemode() != 3
								// in the lobby the connection is live before any game is loaded
								&& _save && _save->getSavedBattle()
								&& !coopTextFieldFocused(_states.empty() ? nullptr : _states.back()))
							{
								// Do not use SavedBattleGame::selectedUnit here. That selection is
								// controlled by the active tactical turn and does not follow an
								// off-turn player's left clicks. mapClick maintains this separate,
								// local-only gift selection for both active and waiting players.
								BattleUnit* giftUnit = _tcpConnection->getGiftSelectedBattleUnit();

								if (_tcpConnection->canGiftBattleUnit(giftUnit))
								{
									// Use the same target-selection dialog in campaign and Custom
									// Battle. The menu calls giftBattleUnit(), which delegates to the
									// persistent Soldier transfer path when the BattleUnit belongs to
									// a campaign soldier. This also remains valid for 3-4 players.
									pushState(new GiftSoldierMenu(giftUnit, (int)giftUnit->getCoopSeat()));
								}
							}

							// Activate chat with Options::keyChat. The key opens the chat only: the screen below never sees it.
							// While a text field has focus (a base name, a save name, a search) the chat does not open, and
							// the key goes to the field.
							if (_event.key.keysym.sym == Options::keyChat && (_tcpConnection->getCoopStatic() == true || _tcpConnection->getServerOwner() == true) && _tcpConnection->getChatMenu()
								&& !coopTextFieldFocused(_states.empty() ? nullptr : _states.back()))
							{
								_tcpConnection->getChatMenu()->setActive(true);
								break;
							}

							// coop: the key that shows or hides the other players' cursors on this machine, saved like any
							// option change. Same guards as the chat key, and not with Ctrl or Alt held (Ctrl+H and
							// Ctrl+Alt+H are the battle's hit log). The screen below never sees it.
							if (_event.key.keysym.sym == Options::keyPartnerCursors && Options::keyPartnerCursors != SDLK_UNKNOWN
								&& (_tcpConnection->getCoopStatic() == true || _tcpConnection->getServerOwner() == true)
								&& !isCtrlPressed() && !isAltPressed()
								&& !coopTextFieldFocused(_states.empty() ? nullptr : _states.back()))
							{
								Options::coopShowPartnerCursors = !Options::coopShowPartnerCursors;
								Options::save();
								Log(LOG_INFO) << "[coop-ui] other players' cursors " << (Options::coopShowPartnerCursors ? "shown" : "hidden");
								break;
							}

							// "ctrl-g" grab input
							if (action.getDetails()->key.keysym.sym == SDLK_g && isCtrlPressed())
							{
								Options::captureMouse = (SDL_GrabMode)(!Options::captureMouse);
								SDL_WM_GrabInput(Options::captureMouse);
							}
							// "ctrl-n" notes UI (coop: not while a text field has focus)
							else if (action.getDetails()->key.keysym.sym == SDLK_n && isCtrlPressed() && !isAltPressed())
							{
								// coop: X-COM's notes are not the alien player's
								if (_save && !containsNotesState() && !CoopAlienView::active(_save) && !coopTextFieldFocused(_states.empty() ? nullptr : _states.back()))
								{
									if (_save->getSavedBattle())
									{
										if (!_save->getSavedBattle()->isBattlescapeStateBusy())
										{
											pushState(new NotesState(OPT_BATTLESCAPE));
										}
									}
									else
									{
										pushState(new NotesState(OPT_GEOSCAPE));
									}
								}
							}
							else if (Options::debug)
							{
								if (action.getDetails()->key.keysym.sym == SDLK_t && isCtrlPressed())
								{
									pushState(new TestState);
								}
								// "ctrl-u" debug UI
								else if (action.getDetails()->key.keysym.sym == SDLK_u && isCtrlPressed())
								{
									Options::debugUi = !Options::debugUi;
									_states.back()->redrawText();
								}
							}
						}

					}

					// coop
					if (_event.type == SDL_KEYDOWN)
						keysBelow.insert(_event.key.keysym.sym);
					else if (_event.type == SDL_KEYUP)
						keysBelow.erase(_event.key.keysym.sym);
					else if (_event.type == SDL_MOUSEBUTTONDOWN)
						buttonsBelow |= SDL_BUTTON(_event.button.button);
					else if (_event.type == SDL_MOUSEBUTTONUP)
						buttonsBelow &= ~SDL_BUTTON(_event.button.button);

					_states.back()->handle(&action);
					break;
			}
			if (!_init)
			{
				// States stack was changed, break the loop so new state
				// can be initialized before processing new events
				break;
			}
		}

		// Process rendering
		if (runningState != PAUSED)
		{
			// Process logic
			coopCloseGoneBaseHolders(); // coop: a dialog closed above a screen whose base is gone - close it before its think()
			_states.back()->think();
			coopThinkCoveredBattle(this); // coop: a covered host battle keeps running the partner's action
			coopRunDeferredBattleRestart(this); // coop: the battle options' OK rebuilds once the battle is quiet
			_fpsCounter->think();
			CoopReport::think(this); // coop: finished report uploads, the corner notice's timer
			CoopFeedback::think(this); // coop: finished bug report and feature request sends, draft saves
			CoopPlayerColours::think(this); // coop: the cursor changes colour when a session starts or ends
			if (Options::FPS > 0 && !(Options::useOpenGL && Options::vSyncForOpenGL))
			{
				// Update our FPS delay time based on the time of the last draw.
				int fps = SDL_GetAppState() & SDL_APPINPUTFOCUS ? Options::FPS : Options::FPSInactive;

				_timeUntilNextFrame = (1000.0f / fps) - (SDL_GetTicks() - _timeOfLastFrame);
			}
			else
			{
				_timeUntilNextFrame = 0;
			}

			if (_init && _timeUntilNextFrame <= 0)
			{
				// make a note of when this frame update occurred.
				_timeOfLastFrame = SDL_GetTicks();
				_fpsCounter->addFrame();
				_screen->clear();
				std::list<State*>::iterator i = _states.end();
				do
				{
					--i;
				}
				while (i != _states.begin() && !(*i)->isScreen());

				for (; i != _states.end(); ++i)
				{
					(*i)->blit();
				}
				CoopReport::drawNotice(this, _screen->getSurface()); // coop: over every screen, under the cursor
				_fpsCounter->blit(_screen->getSurface());
				_cursor->blit(_screen->getSurface());

				// coop
				// chat menu draw
				if (_tcpConnection->getChatMenu())
				{
					_tcpConnection->getChatMenu()->draw(_screen->getSurface());
					_tcpConnection->getChatMenu()->update();
					_tcpConnection->getChatMenu()->updateMiniChat();
					_tcpConnection->getChatMenu()->drawMiniChat(_screen->getSurface());

				}

				// coop: a screenshot for a report holds everything the player sees; screenshot mode's red frame and
				// reminder go over it afterwards
				CoopFeedback::captureShot(this, _screen->getSurface());
				CoopFeedback::drawShotMode(this, _screen->getSurface());

				_screen->flip();
			}
		}

		// Save on CPU
		switch (runningState)
		{
			case RUNNING:
				SDL_Delay(1); //Save CPU from going 100%
				break;
			case SLOWED: case PAUSED:
				SDL_Delay(100); break; //More slowing down.
		}
	}

	Options::save();
}

/**
 * Stops the state machine and the game is shut down.
 */
void Game::quit()
{
	// Hard-learned lesson: there's a billion+ situations, where this causes a corrupted save and subsequent crashes. It's not worth it!
#if 0
	// Always save ironman
	if (_save != 0 && _save->isIronman() && !_save->getName().empty())
	{
		std::string filename = CrossPlatform::sanitizeFilename(_save->getName()) + ".sav";
		_save->save(filename, _mod);
	}
#endif
	_quit = true;
}

/**
 * Changes the audio volume of the music and
 * sound effect channels.
 * @param sound Sound volume, from 0 to MIX_MAX_VOLUME.
 * @param music Music volume, from 0 to MIX_MAX_VOLUME.
 * @param ui UI volume, from 0 to MIX_MAX_VOLUME.
 */
void Game::setVolume(int sound, int music, int ui)
{
	if (!Options::mute)
	{
		if (sound >= 0)
		{
			sound = volumeExponent(sound) * (double)SDL_MIX_MAXVOLUME;
			Mix_Volume(-1, sound);
			if (_save && _save->getSavedBattle())
			{
				Mix_Volume(3, sound * _save->getSavedBattle()->getAmbientVolume());
			}
			else
			{
				// channel 3: reserved for ambient sound effect.
				Mix_Volume(3, sound / 2);
			}
			// channel 4: reserved for unit responses
			Mix_Volume(4, sound);
		}
		if (music >= 0)
		{
			music = volumeExponent(music) * (double)SDL_MIX_MAXVOLUME;
			Mix_VolumeMusic(music);
		}
		if (ui >= 0)
		{
			ui = volumeExponent(ui) * (double)SDL_MIX_MAXVOLUME;
			Mix_Volume(1, ui);
			Mix_Volume(2, ui);
		}
	}
}

double Game::volumeExponent(int volume)
{
	return (exp(log(Game::VOLUME_GRADIENT + 1.0) * volume / (double)SDL_MIX_MAXVOLUME) -1.0 ) / Game::VOLUME_GRADIENT;
}

/**
 * Pops all the states currently in stack and pushes in the new state.
 * A shortcut for cleaning up all the old states when they're not necessary
 * like in one-way transitions.
 * @param state Pointer to the new state.
 */
void Game::setState(State *state)
{
	while (!_states.empty())
	{
		popState();
	}
	pushState(state);
	_init = false;
}

/**
 * Pushes a new state into the top of the stack and initializes it.
 * The new state will be used once the next game cycle starts.
 * @param state Pointer to the new state.
 */
void Game::pushState(State *state)
{
	_states.push_back(state);
	// the screen record. pushState/popState are the COMPLETE chokepoint
	// onto the screen stack (private member, no friends, const accessor), so this
	// pair is a full history of what was shown - including the direct pushes that
	// bypass the geoscape popup queue. LOG_INFO because Release runs at LOG_INFO.
	Log(LOG_INFO) << "[coop-ui] push " << typeid(*state).name()
		<< " depth=" << _states.size();
	SharedEcon::noteReportContext(this); // coop: what a crash report of this session says it ran
	_init = false;
}

/**
 * Pops the last state from the top of the stack. Since states
 * can't actually be deleted mid-cycle, it's moved into a separate queue
 * which is cleared at the start of every cycle, so the transition
 * is seamless.
 */
void Game::popState()
{
	State *popped = _states.back();
	_deleted.push_back(popped);
	_states.pop_back();
	// the matching record. The state is still alive here (the delete
	// happens at the start of the next cycle), so typeid is safe, and depth is
	// the size AFTER the pop - so a pop's depth is its push's depth minus one.
	Log(LOG_INFO) << "[coop-ui] pop  " << typeid(*popped).name()
		<< " depth=" << _states.size();
	SharedEcon::noteReportContext(this); // coop: what a crash report of this session says it ran
	_init = false;
}

/**
 * coop: in a co-op world, is @a base gone from the
 * live base list? Pointers are compared, never dereferenced, so a freed base may be passed. Single player, no world, a null base: never.
 */
bool State::coopBaseGone(const Base *base)
{
	SavedGame *save = _game ? _game->getSavedGame() : nullptr;
	if (!base || !save || !save->isCoopSave())
	{
		return false;
	}
	for (const Base *live : *save->getBases())
	{
		if (live == base)
		{
			return false;
		}
	}
	return true;
}

/// coop: coopBaseGone for any base of a list (a null entry is never gone).
bool State::coopBasesGone(const std::vector<Base*> &bases)
{
	for (const Base *base : bases)
	{
		if (coopBaseGone(base))
		{
			return true;
		}
	}
	return false;
}

/**
 * coop: in a co-op world, is the craft with this type and number gone from @a base (sold, sent away or used up by the
 * other player)? A craft that is still there may have moved in the list: @a index follows it.
 */
bool State::coopCraftGone(const Base *base, const std::pair<std::string, int> &id, size_t &index)
{
	SavedGame *save = _game ? _game->getSavedGame() : nullptr;
	if (!base || !save || !save->isCoopSave())
	{
		return false;
	}
	const auto &crafts = *base->getCrafts();
	for (size_t i = 0; i < crafts.size(); ++i)
	{
		if (crafts[i]->getUniqueId() == id)
		{
			index = i;
			return false;
		}
	}
	return true;
}

/**
 * coop: in a co-op world, is the soldier with this number gone from @a base (no base: from the dead)? A soldier that is
 * still there may have moved in the list: @a index follows it.
 */
bool State::coopSoldierGone(Base *base, int id, size_t &index)
{
	SavedGame *save = _game ? _game->getSavedGame() : nullptr;
	if (id < 0 || !save || !save->isCoopSave())
	{
		return false;
	}
	const auto &soldiers = base ? *base->getSoldiers() : *save->getDeadSoldiers();
	for (size_t i = 0; i < soldiers.size(); ++i)
	{
		if (soldiers[i]->getId() == id)
		{
			index = i;
			return false;
		}
	}
	return true;
}

/// coop: the same for a screen that keeps the soldier itself. The host's answer to an order can put a new object in the
/// place of the old one, which is deleted: @a soldier follows the number.
bool State::coopSoldierGone(Base *base, int id, Soldier *&soldier)
{
	SavedGame *save = _game ? _game->getSavedGame() : nullptr;
	if (id < 0 || !save || !save->isCoopSave())
	{
		return false;
	}
	size_t index = 0;
	if (coopSoldierGone(base, id, index))
	{
		return true;
	}
	soldier = (base ? base->getSoldiers() : save->getDeadSoldiers())->at(index);
	return false;
}

/**
 * coop: in a co-op world, is @a facility gone from @a base? The pointer is compared first, so a freed facility may be
 * passed; the rule tells a new facility that got the memory of the old one.
 */
bool State::coopFacilityGone(Base *base, const BaseFacility *facility, const RuleBaseFacility *rule)
{
	SavedGame *save = _game ? _game->getSavedGame() : nullptr;
	if (!base || !facility || !save || !save->isCoopSave())
	{
		return false;
	}
	for (const BaseFacility *live : *base->getFacilities())
	{
		if (live == facility)
		{
			return live->getRules() != rule;
		}
	}
	return true;
}

/// coop: the default close of a screen whose base is gone - a plain pop, as the eleven SHARED base screens do.
void State::coopCloseGoneBase()
{
	_game->popState();
}

/**
 * coop: the other player removed a base (SHARED fac_dismantle or base_destroyed),
 * or a world reload replaced every base. Every screen on top that still shows such a base closes, top down, before
 * it runs init(), handle() or think() again; the first screen that does not stops it (BasescapeState falls back to the first base itself, a
 * co-op dialog stays). Called right after the co-op drain and right before think().
 */
void Game::coopCloseGoneBaseHolders()
{
	while (_states.size() > 1 && _states.back()->coopHoldsGoneBase())
	{
		State *top = _states.back();
		const size_t before = _states.size();
		Log(LOG_INFO) << "[coop] removed base: closed " << typeid(*top).name() << " - the base it shows is gone, or the object of the base";
		top->coopCloseGoneBase();
		if (_states.size() >= before)
		{
			break; // the close did not pop: never loop
		}
	}
}

/**
 * Sets a new saved game for the game to use.
 * @param save Pointer to the saved game.
 */
void Game::setSavedGame(SavedGame *save)
{
	delete _save;
	_save = save;
}

/**
 * Loads the mods specified in the game options.
 */
void Game::loadMods()
{
	Mod::resetGlobalStatics();
	delete _mod;
	_mod = new Mod();
	_mod->loadAll();
}

/**
 * Sets whether the mouse is activated.
 * If it is, mouse events are processed, otherwise
 * they are ignored and the cursor is hidden.
 * @param active Is mouse activated?
 */
void Game::setMouseActive(bool active)
{
	_mouseActive = active;
	_cursor->setVisible(active);
}

/**
 * Returns whether current state is *state
 * @param state The state to test against the stack state
 * @return Is state the current state?
 */
bool Game::isState(State *state) const
{
	return !_states.empty() && _states.back() == state;
}

/**
 * Returns whether a UfopaediaStartState is in the background.
 * @return Is there a UfopaediaStartState in the background?
 */
bool Game::containsUfopaediaStartState() const
{
	for (auto* state : _states)
	{
		auto* pedia = dynamic_cast<UfopaediaStartState*>(state);
		if (pedia)
		{
			return true;
		}
	}
	return false;
}

/**
 * Returns whether a NotesState is in the background.
 * @return Is there a NotesState in the background?
 */
bool Game::containsNotesState() const
{
	for (auto* state : _states)
	{
		auto* notes = dynamic_cast<NotesState*>(state);
		if (notes)
		{
			return true;
		}
	}
	return false;
}

/**
 * Returns the GeoscapeState from the background (if available).
 * @return Pointer to GeoscapeState, or nullptr if not available.
 */
GeoscapeState* Game::getGeoscapeState() const
{
	for (auto* state : _states)
	{
		auto* geoscape = dynamic_cast<GeoscapeState*>(state);
		if (geoscape)
		{
			return geoscape;
		}
	}
	return nullptr;
}

/**
 * Checks if the game is currently quitting.
 * @return whether the game is shutting down or not.
 */
bool Game::isQuitting() const
{
	return _quit;
}

/**
 * Loads the most appropriate languages
 * given current system and game options.
 */
void Game::loadLanguages()
{
	const std::string defaultLang = "en-US";
	std::string currentLang = defaultLang;

	// No language set, detect based on system
	if (Options::language.empty())
	{
		std::string locale = CrossPlatform::getLocale();
		std::string lang = locale.substr(0, locale.find_first_of('-'));
		// Try to load full locale
		if (Language::isSupported(locale) && FileMap::fileExists("Language/" + locale + ".yml"))
		{
			currentLang = locale;
		}
		else
		{
			// Try to load language locale
			if (Language::isSupported(lang) && FileMap::fileExists("Language/" + lang + ".yml"))
			{
				currentLang = lang;
			}
			// Give up, use default
			else
			{
				currentLang = defaultLang;
			}
		}
	}
	else
	{
		// Use options language
		if (FileMap::fileExists("Language/" + Options::language + ".yml"))
		{
			currentLang = Options::language;
		}
		// Language not found, use default
		else
		{
			currentLang = defaultLang;
		}
	}
	Options::language = currentLang;

	delete _lang;
	_lang = new Language();

	const std::string dirLanguage = "Language/";
	const std::string dirLanguageAndroid = "Language/Android/";
	const std::string dirLanguageOXCE = "Language/OXCE/";
	const std::string dirLanguageTechnical = "Language/Technical/";

	const std::string defaultLangYml = defaultLang + ".yml";
	const std::string currentLangYml = currentLang + ".yml";

	// get vertical VFS map slices for the four filenames,
	// then submit frecs in lockstep to the _lang->loadFile().

	auto slice = FileMap::getSlice(dirLanguage + defaultLangYml);
	auto sliceAndroid = FileMap::getSlice(dirLanguageAndroid + defaultLangYml);
	auto sliceOXCE = FileMap::getSlice(dirLanguageOXCE + defaultLangYml);
	auto sliceTechnical = FileMap::getSlice(dirLanguageTechnical + defaultLangYml);

	auto slice2 = FileMap::getSlice(dirLanguage + currentLangYml);
	auto sliceAndroid2 = FileMap::getSlice(dirLanguageAndroid + currentLangYml);
	auto sliceOXCE2 = FileMap::getSlice(dirLanguageOXCE + currentLangYml);
	auto sliceTechnical2 = FileMap::getSlice(dirLanguageTechnical + currentLangYml);

	bool twoLangs = currentLang != defaultLang;
	for (size_t i = 0; i < slice.size(); ++i) {
		if (slice[i]) { _lang->loadFile(slice[i]); }
		if (twoLangs && slice2[i]) { _lang->loadFile(slice2[i]); }
		if (sliceAndroid[i]) { _lang->loadFile(sliceAndroid[i]); }
		if (twoLangs && sliceAndroid2[i]) { _lang->loadFile(sliceAndroid2[i]); }
		if (sliceOXCE[i]) { _lang->loadFile(sliceOXCE[i]); }
		if (twoLangs && sliceOXCE2[i]) { _lang->loadFile(sliceOXCE2[i]); }
		if (sliceTechnical[i]) { _lang->loadFile(sliceTechnical[i]); }
		if (twoLangs && sliceTechnical2[i]) { _lang->loadFile(sliceTechnical2[i]); }
	}

	_lang->loadRule(_mod->getExtraStrings(), defaultLang);
	if (twoLangs)
		_lang->loadRule(_mod->getExtraStrings(), currentLang);
}

/**
 * Initializes the audio subsystem.
 */
void Game::initAudio()
{
	if (SDL_InitSubSystem(SDL_INIT_AUDIO) < 0)
	{
		Log(LOG_ERROR) << SDL_GetError();
		Log(LOG_WARNING) << "No sound device detected, audio disabled.";
		Options::mute = true;
		return;
	}

	Uint16 format = MIX_DEFAULT_FORMAT;
	if (Options::audioBitDepth == 8)
		format = AUDIO_S8;

	if (Options::audioSampleRate % 11025 != 0)
	{
		Log(LOG_WARNING) << "Custom sample rate " << Options::audioSampleRate << "Hz, audio that doesn't match will be distorted!";
		Log(LOG_WARNING) << "SDL_mixer only supports multiples of 11025Hz.";
	}
	int minChunk = Options::audioSampleRate / 11025 * 512;
	Options::audioChunkSize = std::max(minChunk, Options::audioChunkSize);

	if (Mix_OpenAudio(Options::audioSampleRate, format, MIX_DEFAULT_CHANNELS, Options::audioChunkSize) != 0)
	{
		Log(LOG_ERROR) << Mix_GetError();
		Log(LOG_WARNING) << "Sound device failed, audio disabled.";
		Options::mute = true;
	}
	else
	{
		Mix_AllocateChannels(16);
		// Set up reserved channels:
		// 0 = not used?
		// 1-2 = UI
		// 3 = ambient
		// 4 = unit responses (OXCE only)
		Mix_ReserveChannels(5);
		Mix_GroupChannels(1, 2, 0);
		Log(LOG_INFO) << "SDL_mixer initialized successfully.";
		setVolume(Options::soundVolume, Options::musicVolume, Options::uiVolume);
	}
}

/**
 * Is CTRL pressed?
 */
bool Game::isCtrlPressed(bool considerTouchButtons) const
{
	if (considerTouchButtons && _ctrl)
	{
		return true;
	}
	return (SDL_GetModState() & KMOD_CTRL) != 0;
}

/**
 * Is ALT pressed?
 */
bool Game::isAltPressed(bool considerTouchButtons) const
{
	if (considerTouchButtons && _alt)
	{
		return true;
	}
	return (SDL_GetModState() & KMOD_ALT) != 0;
}

/**
 * Is SHIFT pressed?
 */
bool Game::isShiftPressed(bool considerTouchButtons) const
{
	if (considerTouchButtons && _shift)
	{
		return true;
	}
	return (SDL_GetModState() & KMOD_SHIFT) != 0;
}

/**
 * Is LMB pressed?
 */
bool Game::isLeftClick(Action* action, bool considerTouchButtons) const
{
	if (considerTouchButtons)
	{
		return (action->getDetails()->button.button == SDL_BUTTON_LEFT) && !_rmb && !_mmb;
	}
	return (action->getDetails()->button.button == SDL_BUTTON_LEFT);
}

/**
 * Is RMB pressed?
 */
bool Game::isRightClick(Action* action, bool considerTouchButtons) const
{
	if (considerTouchButtons)
	{
		return (action->getDetails()->button.button == SDL_BUTTON_RIGHT) || ((action->getDetails()->button.button == SDL_BUTTON_LEFT) && _rmb);
	}
	return (action->getDetails()->button.button == SDL_BUTTON_RIGHT);
}

/**
 * Is MMB pressed?
 */
bool Game::isMiddleClick(Action* action, bool considerTouchButtons) const
{
	if (considerTouchButtons)
	{
		return (action->getDetails()->button.button == SDL_BUTTON_MIDDLE) || ((action->getDetails()->button.button == SDL_BUTTON_LEFT) && _mmb);
	}
	return (action->getDetails()->button.button == SDL_BUTTON_MIDDLE);
}

/**
 * Resets the touch button flags.
 */
void Game::resetTouchButtonFlags()
{
	_ctrl = false;
	_alt = false;
	_shift = false;
	_rmb = false;
	_mmb = false;
	_scrollStep = 1;
}

connectionTCP* Game::getCoopMod()
{
	return _tcpConnection;
}

}
