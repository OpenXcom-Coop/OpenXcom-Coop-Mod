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
#include <SDL.h>
#include <atomic>
#include <string>
#include <utility>
#include <vector>
#include "../Engine/Unicode.h"

namespace OpenXcom
{
class Font;
class Game;

struct ChatMessage
{
	std::string time;
	std::string player;
	std::string text;
	int seat = -1; // who wrote it, for the colour of the name. -1 = the game itself
	bool toSide = false; // coop: only the players of one side read it
};

class ChatMenu
{
  public:
	ChatMenu(OpenXcom::Font* gameFont, OpenXcom::Game* game);
	void setActive(bool state);
	bool isActive() const;
	void handleEvent(const SDL_Event& event);
	// coop: is this point (the game's screen coordinates, where draw() puts the window) inside the chat window?
	bool containsPoint(double x, double y) const;
	void draw(SDL_Surface* screen);
	void addMessage(std::string time, std::string player, std::string text, bool toSide = false, int seat = -1);
	// coop: with players on both sides and an ally here, a message goes to the own side or to everybody (TAB). Else to everybody
	bool hasSides() const;
	bool writesToSide() const;
	void clearMessages();
	// coop: the player in seat @a from has seat @a to now, -1 = is gone and the place is free: the lines follow
	void changeSeat(int from, int to);
	void drawMiniChat(SDL_Surface* screen);
	void updateMiniChat();
	void update();
	// coop: read-only view of the chat lines (the synced_options_state probe)
	const std::vector<ChatMessage>& getMessages() const;
	// coop: top and height of every line in the open window, as drawn last (the chat_lines probe)
	const std::vector<std::pair<int, int> >& getDrawnLines() const { return _drawn; }
	const std::vector<std::vector<std::string> >& getDrawnRows() const { return _drawnRows; }
	// coop: this player says it: a line here and a message to the other players, or to those of its side only
	void say(const std::string& text, bool toSide);
	// coop: a local system line (the synced-option change), stamped with this machine's time
	void addSystemMessage(const std::string& player, const std::string& text);

  private:
	std::atomic<bool> active;
	std::vector<ChatMessage> messages;
	std::vector<ChatMessage> miniMessages;
	Uint32 lastChatClear = 0;
	Uint32 lastMiniChatClear = 0;
	Uint32 pingSentTime = 0;
	std::string inputText;
	bool _toAll = false; // coop: the switch, for a game with sides
	bool _lineToSide = false; // coop: the line that is being written is for the own side, also when the last ally leaves
	OpenXcom::Font* _font;
	OpenXcom::Game* _game;
	/// Where the next letter goes.
	struct Pen { int x, y; std::vector<std::string>* rows; }; // rows: what stands in each row, nullptr = nobody asks
	void drawText(SDL_Surface* screen, const std::string& text, int x, int y, int maxWidth);
	void drawText(SDL_Surface* screen, const std::string& text, Pen& pen, int left, int maxWidth, const SDL_Color* colors = nullptr);
	int drawLine(SDL_Surface* screen, const ChatMessage& msg, bool withTime, int x, int y, int maxWidth,
		std::vector<std::string>* rows = nullptr);
	int rowHeight() const;
	std::vector<std::pair<int, int> > _drawn; // top and height of every line in the window, as drawn last
	std::vector<std::vector<std::string> > _drawnRows; // the rows of each of these lines
	bool wordFits(const UString& text, size_t word, int x, int right) const;
	std::string getCurrentTime();
	std::string senderText(const ChatMessage& msg) const;
};

}

