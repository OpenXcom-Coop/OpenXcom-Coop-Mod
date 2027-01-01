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
#include "CoopNet.h"
#include "CoopPlayers.h"
#include "CoopLines.h"
#include "../Engine/Logger.h"

namespace OpenXcom
{

namespace CoopNet
{

namespace
{

int g_sender = -1; // game thread

bool isClient(int seat)
{
	return seat > 0 && CoopPlayers::isConnected(seat);
}

bool onHost(const char* what, const Json::Value& message)
{
	if (CoopPlayers::mySeat() == 0)
		return true;
	Log(LOG_ERROR) << "[coop-net] " << what << " is for the host only, not sent: "
		<< message.get("state", "").asString();
	return false;
}

}

bool sendTo(int seat, const Json::Value& message)
{
	if (!onHost("sendTo", message) || !isClient(seat))
		return false;
	return CoopLines::send(seat, message.toStyledString());
}

void sendToSide(int side, const Json::Value& message)
{
	if (!onHost("sendToSide", message))
		return;
	for (int seat : CoopPlayers::onSide(side))
		sendTo(seat, message);
}

void sendAll(const Json::Value& message)
{
	sendAllExcept(-1, message);
}

void sendAllExcept(int seat, const Json::Value& message)
{
	if (!onHost("sendAllExcept", message))
		return;
	for (int other : CoopPlayers::clients())
		if (other != seat)
			sendTo(other, message);
}

void sendToHost(const Json::Value& message)
{
	if (CoopPlayers::mySeat() == 0)
	{
		Log(LOG_ERROR) << "[coop-net] sendToHost is for clients only, not sent: " << message.get("state", "").asString();
		return;
	}
	CoopLines::send(0, message.toStyledString());
}

bool answer(const Json::Value& message)
{
	return g_sender >= 0 && CoopLines::send(g_sender, message.toStyledString());
}

int sender()
{
	return g_sender;
}

SenderScope::SenderScope(int seat) : _before(g_sender)
{
	g_sender = seat;
}

SenderScope::~SenderScope()
{
	g_sender = _before;
}

}

}
