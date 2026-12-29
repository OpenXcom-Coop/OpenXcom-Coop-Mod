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
#include <memory>
#include <mutex>
#include <thread>
#include <utility>

namespace OpenXcom
{

/**
 * Runs `work` on a thread of its own that nobody waits for.
 * The work begins only after the thread has been detached. In the Windows XP version, a thread that ends before detach() can crash the next
 * one: the compiler's thread library gives its record to that thread and clears it a moment later.
 */
template <typename Work>
void coopStartDetached(Work work)
{
	const std::shared_ptr<std::mutex> notDetached = std::make_shared<std::mutex>();
	const std::lock_guard<std::mutex> hold(*notDetached);
	std::thread([notDetached, work = std::move(work)]() mutable
	{
		{
			const std::lock_guard<std::mutex> wait(*notDetached);
		}
		work();
	}).detach();
}

}
