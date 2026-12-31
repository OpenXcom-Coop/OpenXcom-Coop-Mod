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
#include "direct_link.h"

#include <juice/juice.h>

#include <cstring>
#include <map>

namespace OpenXcom
{

namespace
{

/// The transport repeats what gets lost, so a reader that fell this far behind loses nothing for good.
const size_t MAX_WAITING_PACKETS = 8192;

// The ports of the links that share one, and how many have it.
std::mutex g_sharedMutex;
std::map<uint16_t, int> g_sharedPorts;

std::string candidateType(const char* candidate)
{
	const char* type = std::strstr(candidate, " typ ");
	if (!type)
		return "?";
	type += 5;
	return std::string(type, std::strcspn(type, " \r\n"));
}

}

std::shared_ptr<DirectLink> DirectLink::create(const Config& config)
{
	std::shared_ptr<DirectLink> link(new DirectLink());
	juice_set_log_level(JUICE_LOG_LEVEL_NONE);
	juice_config_t c;
	std::memset(&c, 0, sizeof(c));
	c.concurrency_mode = config.sharesPort ? JUICE_CONCURRENCY_MODE_MUX : JUICE_CONCURRENCY_MODE_POLL;
	if (!config.stunHost.empty())
	{
		c.stun_server_host = config.stunHost.c_str();
		c.stun_server_port = config.stunPort;
	}
	if (!config.bindAddress.empty())
		c.bind_address = config.bindAddress.c_str();
	c.local_port_range_begin = config.localPort;
	c.local_port_range_end = config.localPort;
	c.user_ptr = link.get();
	c.cb_gathering_done = [](juice_agent_t*, void* user) {
		static_cast<DirectLink*>(user)->_gathered.store(true);
	};
	c.cb_recv = [](juice_agent_t*, const char* data, size_t size, void* user) {
		DirectLink* self = static_cast<DirectLink*>(user);
		std::lock_guard<std::mutex> lock(self->_mutex);
		if (self->_received.size() < MAX_WAITING_PACKETS)
			self->_received.emplace_back(data, size);
	};
	link->_agent = juice_create(&c);
	if (!link->_agent)
		return nullptr;
	if (config.sharesPort)
	{
		link->_sharedPort = config.localPort;
		std::lock_guard<std::mutex> lock(g_sharedMutex);
		++g_sharedPorts[link->_sharedPort];
	}
	return link;
}

bool DirectLink::isShared(uint16_t port)
{
	std::lock_guard<std::mutex> lock(g_sharedMutex);
	return g_sharedPorts.count(port) != 0;
}

DirectLink::~DirectLink()
{
	if (_sharedPort != 0)
	{
		std::lock_guard<std::mutex> lock(g_sharedMutex);
		const auto it = g_sharedPorts.find(_sharedPort);
		if (--it->second == 0)
			g_sharedPorts.erase(it);
	}
	if (_agent)
		juice_destroy(_agent);
}

bool DirectLink::gather()
{
	return juice_gather_candidates(_agent) == JUICE_ERR_SUCCESS;
}

std::string DirectLink::description() const
{
	char text[JUICE_MAX_SDP_STRING_LEN];
	if (juice_get_local_description(_agent, text, sizeof(text)) != JUICE_ERR_SUCCESS || !std::strstr(text, "a=candidate:"))
		return std::string();
	return text;
}

bool DirectLink::setRemote(const std::string& description)
{
	return juice_set_remote_description(_agent, description.c_str()) == JUICE_ERR_SUCCESS
		&& juice_set_remote_gathering_done(_agent) == JUICE_ERR_SUCCESS;
}

bool DirectLink::connected() const
{
	const juice_state_t state = juice_get_state(_agent);
	return state == JUICE_STATE_CONNECTED || state == JUICE_STATE_COMPLETED;
}

bool DirectLink::failed() const
{
	return juice_get_state(_agent) == JUICE_STATE_FAILED;
}

void DirectLink::send(const char* data, size_t size)
{
	juice_send(_agent, data, size);
}

bool DirectLink::receive(std::string& packet)
{
	std::lock_guard<std::mutex> lock(_mutex);
	if (_received.empty())
		return false;
	packet = std::move(_received.front());
	_received.pop_front();
	return true;
}

std::string DirectLink::describe() const
{
	char local[JUICE_MAX_CANDIDATE_SDP_STRING_LEN] = "", remote[JUICE_MAX_CANDIDATE_SDP_STRING_LEN] = "";
	if (juice_get_selected_candidates(_agent, local, sizeof(local), remote, sizeof(remote)) != JUICE_ERR_SUCCESS)
		return "direct";
	return "direct, " + candidateType(local) + " to " + candidateType(remote);
}

}
