#pragma once
#include <vector>

namespace OpenXcom
{

class Base;

/**
 * How the places of one craft are divided among the players.
 *
 * The places are dealt to the players in turn, one at a time, until the craft is full: 20 places are 7, 7 and 6 for
 * three players, 15 places are 8 and 7 for two. The player whose craft it is is dealt to first, the others follow in
 * the order of their seats, so a craft with a single place belongs to its owner's pilot.
 *
 * A Shared campaign has no such shares: everybody fills the one craft together.
 */
namespace CraftSeats
{

/// The places of a player when @a capacity places are dealt to @a players players. @a turn: 0 for the player who is
/// dealt to first, 1 for the next one.
int dealt(int capacity, int players, int turn);

/// The share of the player in seat @a seat when the places are dealt to the players in @a seats: @a firstSeat is dealt
/// to first, then the others in the order of the list. 0 for a player who is not on the list.
int share(int capacity, const std::vector<int>& seats, int firstSeat, int seat);

/// The seats of all players who share the crafts of this game: everybody on X-COM's side.
std::vector<int> sharers();

/// The seat of the player who owns @a base (0, the host, for a base without an owner's name).
int ownerSeat(const Base* base);

}

}
