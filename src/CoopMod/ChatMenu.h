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
#include <vector>

namespace OpenXcom
{
class Font;
class Game;

struct ChatMessage
{
	std::string time;
	std::string player;
	std::string text;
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
	void addMessage(std::string time, std::string player, std::string text, bool toSide = false);
	// coop: with players on both sides and an ally here, a message goes to the own side or to everybody (TAB). Else to everybody
	bool hasSides() const;
	bool writesToSide() const;
	// coop: sends a line as the input box does, without the window
	void say(const std::string& text);
	void clearMessages();
	void drawMiniChat(SDL_Surface* screen);
	void updateMiniChat();
	void update();
	// coop: read-only view of the chat lines (the synced_options_state probe)
	const std::vector<ChatMessage>& getMessages() const;
	// coop: this player says it: a line here and a message to the other players
	void say(const std::string& text);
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
	OpenXcom::Font* _font;
	OpenXcom::Game* _game;
	void drawText(SDL_Surface* screen, const std::string& text, int x, int y, int maxWidth);
	std::string getCurrentTime();
	std::string senderText(const ChatMessage& msg) const;
};

}

