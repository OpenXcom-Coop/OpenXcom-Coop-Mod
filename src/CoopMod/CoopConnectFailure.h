#pragma once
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
#include <cstdint>
#include <string>

namespace OpenXcom
{

// Why the last host or join attempt failed, in plain words for the failure dialogs
// (CoopState 16, 440 and COOP_DLG_HOST_FAILED). Every note is also written to openxcom.log.
// Safe from any thread. Take returns the reason and clears it.
void coopNoteConnectFailure(const std::string& reason);
std::string coopTakeConnectFailure();

// Why the running connection was ended, when it was not the partner who left: shown by the dialogs that
// tell a player about it (CoopState 20, 21 and the host's wait). Empty again once a new connection starts.
void coopNoteConnectionEnd(const std::string& reason);
std::string coopConnectionEnd();

// Why this machine cannot listen on `port` right now, or "" when it can (or when port is 0).
// `udp` checks a UDP port instead of a TCP one. Opens and closes a socket of its own.
// `usedByOther` tells whether the reason is another program that has the port.
std::string coopListenFailureText(int port, bool udp, bool* usedByOther = nullptr);

// Plain words for a socket error code, e.g. "connection refused (10061)".
std::string coopSocketErrorText(int code);

// One plain TCP connect to the address (network byte order) and port, waiting at most timeoutMs;
// the OS error it fails with (a timeout reads as "timed out"), or 0 when it connects.
// SDL_net's own failed connect leaves no error code to read (it is reset by its cleanup).
int coopConnectProbeError(uint32_t addrNetworkOrder, int port, int timeoutMs);

// Why a join to `where` ("ip:port") failed, from the OS error of the failed connect (0 = unknown).
std::string coopConnectFailureText(const std::string& where, int osError);

}
