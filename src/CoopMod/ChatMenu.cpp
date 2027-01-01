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
#include "ChatMenu.h"
#include "../Battlescape/BattlescapeGame.h"
#include "../Battlescape/Camera.h"
#include "../Battlescape/Map.h"
#include "../Engine/Font.h"
#include "../Engine/Game.h"
#include "../Engine/Surface.h"
#include "../Engine/Unicode.h"
#include "../Savegame/SavedBattleGame.h"
#include "../Savegame/SavedGame.h"
#include "CoopPlayerColours.h"
#include "CoopPlayers.h"
#include "../Engine/Palette.h"
#include "../Mod/Mod.h"
#include "CoopSide.h" // coop: who reads a message
#include "../Engine/Language.h"
#include "CoopReport.h" // coop: the mini chat starts below the report corner notice
#include <ctime>
#include <algorithm>
#include <sstream>

namespace OpenXcom
{

ChatMenu::ChatMenu(Font* gameFont, Game* game) : active(false), _font(gameFont), _game(game) {}

void ChatMenu::setActive(bool state)
{
	_game->getCoopMod()->_isChatActiveStatic = state;

	active.store(state);
}

bool ChatMenu::isActive() const
{
	return active.load();
}

// Chat window near top-left, slightly bigger for readability (draw() and containsPoint())
static const SDL_Rect CHAT_BOX = {10, 10, 220, 140};

bool ChatMenu::containsPoint(double x, double y) const
{
	return x >= CHAT_BOX.x && x < CHAT_BOX.x + CHAT_BOX.w && y >= CHAT_BOX.y && y < CHAT_BOX.y + CHAT_BOX.h;
}

std::string ChatMenu::getCurrentTime()
{
	std::time_t t = std::time(nullptr);
	std::tm* tm = std::localtime(&t);
	char buffer[6];
	std::strftime(buffer, sizeof(buffer), "%H:%M", tm);
	return std::string(buffer);
}

void ChatMenu::handleEvent(const SDL_Event& event)
{
	if (!isActive())
		return;

	if (event.type == SDL_KEYDOWN)
	{

		if (event.key.keysym.sym == SDLK_BACKSPACE && !inputText.empty())
		{
			// Remove last UTF-8 character properly
			inputText = Unicode::codePointSubstrUTF8(inputText, 0, Unicode::codePointLengthUTF8(inputText) - 1);
		}
		else if (event.key.keysym.sym == SDLK_TAB)
		{
			if (hasSides())
			{
				_toAll = !_toAll;
				_lineToSide = writesToSide();
			}
		}
		else if (event.key.keysym.sym == SDLK_RETURN)
		{
			if (!inputText.empty())
			{
				say(inputText, _lineToSide);
				inputText.clear();
			}
		}
		else if (event.key.keysym.unicode >= 32)
		{
			// Calculate the current length in characters (UTF-8 code points)
			int length = Unicode::codePointLengthUTF8(inputText);

			if (length < 30) // allow only if under 30 characters
			{
				if (inputText.empty())
					_lineToSide = writesToSide();
				// Convert a single character to UTF-8 using OpenXcom Unicode
				OpenXcom::UString u32char;
				u32char.push_back(static_cast<OpenXcom::UCode>(event.key.keysym.unicode));
				inputText += OpenXcom::Unicode::convUtf32ToUtf8(u32char);
			}
		}
	}
}

bool ChatMenu::hasSides() const
{
	return CoopSide::pvpOneWorld(_game->getSavedGame()) && CoopSide::mySideHasOthers();
}

bool ChatMenu::writesToSide() const
{
	return hasSides() && !_toAll;
}

void ChatMenu::say(const std::string& text, bool toSide)
{
	ChatMessage msg;
	msg.time = getCurrentTime();
	msg.player = _game->getCoopMod()->getHostName();
	msg.text = text;
	msg.seat = CoopPlayers::mySeat();
	msg.toSide = toSide;

	if (_game->getCoopMod()->getCoopStatic())
	{
		Json::Value root;
		root["state"] = "chat_message";
		root["msg_time"] = msg.time;
		root["msg_player"] = msg.player;
		root["msg_text"] = msg.text;
		root["seat"] = msg.seat;
		if (msg.toSide)
		{
			root["to"] = "side";
			CoopSide::sendToMySide(root);
		}
		else
		{
			_game->getCoopMod()->sendTCPPacketData(root.toStyledString());
		}
	}

	messages.push_back(msg);
	if (messages.size() > 8)
		messages.erase(messages.begin());
}

// The writer of a line, with a mark when only one side reads it.
std::string ChatMenu::senderText(const ChatMessage& msg) const
{
	if (!msg.toSide)
		return msg.player;
	return _game->getLanguage()->getString("STR_COOP_CHAT_SIDE_LINE").arg(msg.player);
}

/// Whether the word that begins at @a word has room from @a x on.
bool ChatMenu::wordFits(const UString& text, size_t word, int x, int right) const
{
	for (size_t i = word; i < text.size() && text[i] != ' '; ++i)
	{
		if (x + _font->getWidth() > right)
			return false;
		x += _font->getChar(text[i]).getCrop()->w;
	}
	return true;
}

/**
 * Draws a text from the pen on and leaves the pen behind it. At the right edge it goes on in the next row, with a whole word
 * unless the word is longer than a row.
 * @param screen Where to draw, nullptr = only move the pen.
 * @param text The text.
 * @param pen Where the next letter goes.
 * @param left The left edge of every row.
 * @param maxWidth The width of a row.
 * @param colors The colours of the letters and of their outline, from light to dark. nullptr = as the font has them.
 */
void ChatMenu::drawText(SDL_Surface* screen, const std::string& text, Pen& pen, int left, int maxWidth, const SDL_Color* colors)
{
	OpenXcom::UString utext = OpenXcom::Unicode::convUtf8ToUtf32(text);

	for (size_t i = 0; i < utext.size(); ++i)
	{
		OpenXcom::UCode uc = utext[i];

		if (uc == ' ')
		{
			pen.x += _font->getWidth() / 2; // smaller space for actual space
			if (pen.rows)
				pen.rows->back() += ' ';
			continue;
		}

		// Wrap if exceeds max width
		const bool newWord = i > 0 && utext[i - 1] == ' ';
		if (pen.x + _font->getWidth() > left + maxWidth
			|| (newWord && !wordFits(utext, i, pen.x, left + maxWidth) && wordFits(utext, i, left, left + maxWidth)))
		{
			pen.y += rowHeight();
			pen.x = left;
			if (pen.rows)
				pen.rows->push_back(std::string());
		}
		if (pen.rows)
			pen.rows->back() += Unicode::convUtf32ToUtf8(UString(1, uc));

		SurfaceCrop glyph = _font->getChar(uc);

		// SDL_Rect: x, y = Sint16, w, h = Uint16
		SDL_Rect dst;
		dst.x = static_cast<Sint16>(pen.x);
		dst.y = static_cast<Sint16>(pen.y);
		dst.w = 0;
		dst.h = 0;

		SDL_Rect crop = *glyph.getCrop();
		Surface* surf = const_cast<Surface*>(glyph.getSurface());
		if (screen && !colors)
			SDL_BlitSurface(surf->getSurface(), &crop, screen, &dst);
		else if (screen)
		{
			// a letter of its own, whose positions 1 to 5 are the colours; 0 is see-through
			SDL_Surface* letter = SDL_CreateRGBSurface(SDL_SWSURFACE, crop.w, crop.h, 8, 0, 0, 0, 0);
			if (letter)
			{
				SDL_SetColors(letter, const_cast<SDL_Color*>(colors), 1, CoopPlayerColours::SHADES);
				SDL_SetColorKey(letter, SDL_SRCCOLORKEY, 0);
				for (int y = 0; y < crop.h; ++y)
					for (int x = 0; x < crop.w; ++x)
						static_cast<Uint8*>(letter->pixels)[y * letter->pitch + x] =
							std::min<Uint8>(surf->getPixel(crop.x + x, crop.y + y), CoopPlayerColours::SHADES);
				SDL_BlitSurface(letter, nullptr, screen, &dst);
				SDL_FreeSurface(letter);
			}
		}

		// Move by actual glyph width, not fixed font width
		pen.x += crop.w;
	}
}

int ChatMenu::rowHeight() const
{
	return _font->getHeight() + 2;
}

/**
 * Draws one line of the chat, the name in the colour of its player.
 * @return The top of the row below it.
 */
int ChatMenu::drawLine(SDL_Surface* screen, const ChatMessage& msg, bool withTime, int x, int y, int maxWidth, std::vector<std::string>* rows)
{
	SDL_Color colors[CoopPlayerColours::SHADES];
	Uint8 clear[CoopPlayerColours::SHADES], outlined[CoopPlayerColours::SHADES];
	const Palette* globe = _game->getMod()->getPalette("PAL_GEOSCAPE", false);
	const bool colored = globe && CoopPlayerColours::seatShades(msg.seat, "PAL_GEOSCAPE", clear);
	if (colored)
	{
		// the letters in the clear colour of the player's cursor, with a dark outline
		CoopPlayerColours::outlinedShades(_game->getMod(), globe->getColors(), msg.seat, outlined);
		for (int i = 0; i < CoopPlayerColours::SHADES; ++i)
			colors[i] = *globe->getColors(i == 0 ? clear[0] : outlined[i]);
	}
	Pen pen = { x, y, rows };
	if (rows)
		rows->push_back(std::string());
	if (withTime)
		drawText(screen, "[" + msg.time + "] ", pen, x, maxWidth);
	drawText(screen, senderText(msg), pen, x, maxWidth, colored ? colors : nullptr);
	drawText(screen, ": " + msg.text, pen, x, maxWidth);
	return pen.y + rowHeight();
}

void ChatMenu::drawText(SDL_Surface* screen, const std::string& text, int x, int y, int maxWidth)
{
	Pen pen = { x, y, nullptr };
	drawText(screen, text, pen, x, maxWidth);
}

void ChatMenu::drawMiniChat(SDL_Surface* screen)
{
	if (isActive() || !_font || miniMessages.empty())
		return;

	int x = 10;
	int y = std::max(10, CoopReport::noticeBottom() + 2); // coop: below the report corner notice

	for (const auto& msg : miniMessages)
	{
		y = drawLine(screen, msg, false, x, y, 250);
	}
}

void ChatMenu::updateMiniChat()
{
	Uint32 now = SDL_GetTicks();
	if (!miniMessages.empty() && (now - lastMiniChatClear) >= 5000) // 5 seconds
	{
		miniMessages.erase(miniMessages.begin()); // delete oldest
		lastMiniChatClear = now;
	}
}

void ChatMenu::update()
{
}

void ChatMenu::draw(SDL_Surface* screen)
{
	if (!isActive() || !_font)
		return;

	SDL_Rect chatBox = CHAT_BOX; // a copy: the blit below may clip it

	// Semi-transparent background
	SDL_Surface* overlay = SDL_CreateRGBSurface(SDL_SRCALPHA, chatBox.w, chatBox.h, 32,
												screen->format->Rmask, screen->format->Gmask, screen->format->Bmask, screen->format->Amask);
	SDL_FillRect(overlay, nullptr, SDL_MapRGBA(screen->format, 30, 30, 30, 255));
	SDL_SetAlpha(overlay, SDL_SRCALPHA, 230); // ~10% transparent
	SDL_BlitSurface(overlay, nullptr, screen, &chatBox);
	SDL_FreeSurface(overlay);

	// Input box
	SDL_Rect inputBox;
	inputBox.x = static_cast<Sint16>(chatBox.x + 5);
	inputBox.y = static_cast<Sint16>(chatBox.y + chatBox.h - (_font->getHeight() + 6));
	inputBox.w = static_cast<Uint16>(chatBox.w - 10);
	inputBox.h = static_cast<Uint16>(_font->getHeight() + 4);

	SDL_FillRect(screen, &inputBox, SDL_MapRGB(screen->format, 40, 40, 40));

	if (inputText.empty() && hasSides())
		drawText(screen, _game->getLanguage()->getString(writesToSide() ? "STR_COOP_CHAT_TO_SIDE" : "STR_COOP_CHAT_TO_ALL"),
			inputBox.x + 3, inputBox.y + 2, inputBox.w - 6);
	else if (inputText.empty())
		drawText(screen, "Type a message...", inputBox.x + 3, inputBox.y + 2, inputBox.w - 6);
	else
		drawText(screen, inputText, inputBox.x + 3, inputBox.y + 2, inputBox.w - 6);

	// Messages: as many of the newest as there is room for, above the two lines below
	const int room = inputBox.y - (_font->getHeight() * 2 + 8) - (chatBox.y + 5);
	size_t first = messages.size();
	for (int used = 0; first > 0; --first)
	{
		used += drawLine(nullptr, messages[first - 1], true, chatBox.x + 5, 0, chatBox.w - 10);
		if (used > room)
			break;
	}
	_drawn.clear();
	_drawnRows.clear();
	int y = chatBox.y + 5;
	for (size_t i = first; i < messages.size(); ++i)
	{
		const int top = y;
		_drawnRows.push_back(std::vector<std::string>());
		y = drawLine(screen, messages[i], true, chatBox.x + 5, y, chatBox.w - 10, &_drawnRows.back());
		_drawn.push_back(std::make_pair(top, y - top));
	}

	// === Camera coordinates with safe null checks ===
	bool hasCamera = false;
	Position camera_position = {0, 0, 0};

	// Draw ping/latency if available
	std::string ping = _game->getCoopMod()->getPing();
	if (_game->getCoopMod()->isCoopSession() == true && _game->getCoopMod()->getCoopStatic() == true)
	{
		std::string latencyText = "Latency: " + ping + " ms";
		drawText(screen, latencyText, chatBox.x + 5, inputBox.y - (_font->getHeight() * 2 + 8), chatBox.w - 10);
	}

	if (_game)
	{
		auto savedGame = _game->getSavedGame();
		if (savedGame)
		{
			auto savedBattle = savedGame->getSavedBattle();
			if (savedBattle && savedGame->coopHasRealBattle()) // coop: an equipment screen's practice battle has no BattlescapeState
			{
				auto battleGame = connectionTCP::isBattlescapeStateLive(savedBattle->getBattleState()) ? savedBattle->getBattleGame() : nullptr; // coop: no BattlescapeState in a briefing or on "all aliens killed"
				if (battleGame)
				{
					auto map = battleGame->getMap();
					if (map)
					{
						auto camera = map->getCamera();
						if (camera)
						{
							camera_position = camera->getCenterPosition();
							hasCamera = true;
						}
					}
				}
			}
		}
	}

	// Draw camera coordinates ONLY if available
	if (hasCamera)
	{
		std::string cameraText = "Camera X:" + std::to_string(camera_position.x) +
								 " Y:" + std::to_string(camera_position.y) +
								 " Z:" + std::to_string(camera_position.z);

		drawText(screen, cameraText, chatBox.x + 5, inputBox.y - (_font->getHeight() + 4), chatBox.w - 10);
	}
}

void ChatMenu::addMessage(std::string time, std::string player, std::string text, bool toSide, int seat)
{
	ChatMessage msg;
	msg.seat = seat;
	msg.time = time;
	msg.player = player;
	msg.text = text;
	msg.toSide = toSide;

	// Add to main chat
	messages.push_back(msg);
	if (messages.size() > 8)
		messages.erase(messages.begin());

	// Add to mini chat
	miniMessages.push_back(msg);
	if (miniMessages.size() > 8)
		miniMessages.erase(miniMessages.begin());

	// Reset mini chat timer so new message is guaranteed to show for 10s
	lastMiniChatClear = SDL_GetTicks();
}

void ChatMenu::changeSeat(int from, int to)
{
	for (std::vector<ChatMessage>* list : { &messages, &miniMessages })
		for (ChatMessage& msg : *list)
			if (msg.seat == from)
				msg.seat = to;
}

void ChatMenu::clearMessages()
{
	messages.clear();
	miniMessages.clear();
	_toAll = false;
}

// coop: read-only view of the chat lines (the synced_options_state probe)
const std::vector<ChatMessage>& ChatMenu::getMessages() const
{
	return messages;
}

// coop: a system line composed locally on this machine (never sent): the
// synced-option change line `[hh:mm] System: <player> changed <option> to <value>`.
void ChatMenu::addSystemMessage(const std::string& player, const std::string& text)
{
	addMessage(getCurrentTime(), player, text);
}

}
