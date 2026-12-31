"""The places of a craft are dealt to the players in turn, by one rule, and never more than the craft has.

The numbers themselves are in test_craft_seat_shares.py.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    craft = (ROOT / "src/Savegame/Craft.cpp").read_text(encoding="utf-8")
    separate = (ROOT / "src/CoopMod/SeparateEcon.cpp").read_text(encoding="utf-8")
    shares = (ROOT / "src/CoopMod/CraftSeats.cpp").read_text(encoding="utf-8")

    # one rule, used for a player's free places, a new campaign's crews and a custom battle's squads
    assert "capacity / players + (turn < capacity % players ? 1 : 0)" in shares
    room = craft.split("int Craft::getSpaceAvailableTo(int seat) const", 1)[1].split("\n}", 1)[0]
    assert "CraftSeats::share(capacity, CraftSeats::sharers(), CraftSeats::ownerSeat(_base), seat)" in room
    assert "std::min(share - getSpaceUsedByOwner(seat), capacity - getSpaceUsed())" in room
    trim = separate.split("void trimInitialCraftCrews", 1)[1].split("\n}", 1)[0]
    assert "CraftSeats::share(" in trim
    for source in (craft, separate):
        assert "(capacity + 1) / 2" not in source
        assert "getMaxUnitsClamped() / 2" not in source

    # an even craft stays 7 and 7, a one-seat craft belongs to its owner's pilot
    dealt = lambda capacity, players, turn: capacity // players + (turn < capacity % players)
    assert [dealt(14, 2, t) for t in (0, 1)] == [7, 7]
    assert [dealt(15, 2, t) for t in (0, 1)] == [8, 7]
    assert [dealt(1, 2, t) for t in (0, 1)] == [1, 0]
    print("PASS the places of a craft are dealt in turn by one rule and stay within the craft")


if __name__ == "__main__":
    main()
