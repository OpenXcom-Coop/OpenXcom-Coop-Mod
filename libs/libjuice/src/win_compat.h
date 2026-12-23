/**
 * Not part of libjuice: added for OpenXcom Coop. See README.md in libs/libjuice.
 *
 * This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at https://mozilla.org/MPL/2.0/.
 */

#ifndef JUICE_WIN_COMPAT_H
#define JUICE_WIN_COMPAT_H

#ifdef _WIN32

#include <winsock2.h>
#include <ws2tcpip.h>

// poll() with select(): Windows XP has no WSAPoll().
int juice_poll(struct pollfd *fds, ULONG nfds, int timeout);

// getaddrinfo() that also works where AI_ADDRCONFIG and AI_NUMERICSERV are unknown (Windows XP).
int juice_getaddrinfo(const char *node, const char *service, const struct addrinfo *hints,
                      struct addrinfo **res);

#endif // _WIN32

#endif // JUICE_WIN_COMPAT_H
