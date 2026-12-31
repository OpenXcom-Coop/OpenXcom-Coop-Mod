#include "CraftSeats.h"
#include <algorithm>
#include <string>
#include "CoopSide.h"
#include "connectionTCP.h"
#include "../Savegame/Base.h"

namespace OpenXcom
{

namespace CraftSeats
{

int dealt(int capacity, int players, int turn)
{
	if (capacity <= 0 || players <= 0 || turn < 0 || turn >= players)
		return 0;
	return capacity / players + (turn < capacity % players ? 1 : 0);
}

int share(int capacity, const std::vector<int>& seats, int firstSeat, int seat)
{
	const auto own = std::find(seats.begin(), seats.end(), seat);
	if (own == seats.end())
		return 0;
	const auto first = std::find(seats.begin(), seats.end(), firstSeat);
	int turn = static_cast<int>(own - seats.begin());
	if (first != seats.end())
	{
		if (own == first)
			turn = 0;
		else if (own < first)
			++turn; // the first player went ahead of this one
	}
	return dealt(capacity, static_cast<int>(seats.size()), turn);
}

std::vector<int> sharers()
{
	std::vector<int> seats;
	for (int seat = 0; seat < connectionTCP::seatCount(); ++seat)
		if (!CoopSide::seatPlaysAliens(connectionTCP::getCoopGamemode(), seat))
			seats.push_back(seat);
	return seats;
}

int ownerSeat(const Base* base)
{
	const std::string owner = base ? base->getOwnerPlayerName() : std::string();
	if (!owner.empty())
		for (int seat = 0; seat < connectionTCP::seatCount(); ++seat)
			if (connectionTCP::seatName(seat) == owner)
				return seat;
	return 0;
}

}

}
