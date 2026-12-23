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
#include <exception>
#include <memory>
#include <string>
#include <json/json.h>

namespace OpenXcom
{

/**
 * Reads a JSON object that came over the network. False for anything else: text that is no JSON, a value that is not an object, brackets
 * nested deeper than the reader allows. JsonCpp throws for the last one, and for every member read from a value that is not an object. The
 * network threads have nobody to catch that, so it would end the game.
 */
inline bool coopReadObject(const std::string& text, Json::Value& object, std::string* why = nullptr)
{
	std::string errors;
	bool read = false;
	try
	{
		Json::CharReaderBuilder builder;
		const std::unique_ptr<Json::CharReader> reader(builder.newCharReader());
		read = reader->parse(text.data(), text.data() + text.size(), &object, &errors);
		if (read && !object.isObject())
			errors = "not an object";
	}
	catch (const std::exception& e)
	{
		read = false;
		errors = e.what();
	}
	if (why)
		*why = errors;
	return read && object.isObject();
}

}
