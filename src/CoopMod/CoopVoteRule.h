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
#include <vector>

namespace OpenXcom
{

/**
 * A question to several players of a co-op game: who is asked, one answer for each of them, and what the answers add up
 * to. No game state is read here. A player who has not answered is waited for, also one who is away.
 */
namespace CoopVoteRule
{

enum class Rule
{
	FirstYes, // one YES is enough, NO needs everybody
	AllYes,   // YES needs everybody, one NO is enough
	Majority  // YES needs more than half of the players who are asked
};

enum class Result { Open, Yes, No };

const int NO_ANSWER = -1, ANSWER_NO = 0, ANSWER_YES = 1;

struct Voter
{
	int seat;
	int answer;
};

struct Ballot
{
	std::vector<Voter> voters;

	Ballot() {}
	explicit Ballot(const std::vector<int>& seats)
	{
		for (int seat : seats)
			voters.push_back(Voter{ seat, NO_ANSWER });
	}

	/// Takes the answer of the player in @a seat. False when that player is not asked or has answered already.
	bool cast(int seat, bool yes)
	{
		for (Voter& voter : voters)
		{
			if (voter.seat != seat)
				continue;
			if (voter.answer != NO_ANSWER)
				return false;
			voter.answer = yes ? ANSWER_YES : ANSWER_NO;
			return true;
		}
		return false;
	}

	bool asks(int seat) const
	{
		for (const Voter& voter : voters)
			if (voter.seat == seat)
				return true;
		return false;
	}

	/// The seats with this answer, in the order they were asked.
	std::vector<int> seats(int answer) const
	{
		std::vector<int> out;
		for (const Voter& voter : voters)
			if (voter.answer == answer)
				out.push_back(voter.seat);
		return out;
	}

	int count(int answer) const { return static_cast<int>(seats(answer).size()); }

	/// How many YES this rule needs from the players who are asked.
	int needed(Rule rule) const
	{
		const int asked = static_cast<int>(voters.size());
		return rule == Rule::AllYes ? asked : rule == Rule::Majority ? asked / 2 + 1 : 1;
	}

	Result result(Rule rule) const
	{
		if (count(ANSWER_YES) >= needed(rule))
			return Result::Yes;
		// NO as soon as the players who are left cannot make it a YES any more
		if (count(ANSWER_YES) + count(NO_ANSWER) < needed(rule))
			return Result::No;
		return Result::Open;
	}
};

}

}
