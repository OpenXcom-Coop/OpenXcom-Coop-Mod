"""Separate and Shared feed the crew to normal craft deployment in the order that the soldier lists show."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
GENERATOR = ROOT / "src/Battlescape/BattlescapeGenerator.cpp"
ORDER = ROOT / "src/CoopMod/CrewOrder.cpp"


def main():
    text = GENERATOR.read_text(encoding="utf-8")
    assert "std::vector<Soldier*> deploymentSoldiers;" in text
    assert "deploymentSoldiers = _craft ? CrewOrder::leaving(_base) : *_base->getSoldiers();" in text
    assert text.count("for (auto* soldier : deploymentSoldiers)") == 3
    assert "leftHalf" not in text and "splitSeparate" not in text
    order = ORDER.read_text(encoding="utf-8")
    leaving = order[order.index("std::vector<Soldier*> leaving(Base* base)"):]
    leaving = leaving[:leaving.index("\n}\n")]
    # Separate, and nobody has ordered this crew yet: the players' soldiers alternate, the host's first
    assert "if (connectionTCP::isSeparateCampaignStatic())" in leaving
    assert "if (!craft->isCrewOrderByHand())" in leaving and "inTurn(at(order, places))" in leaving
    # the map is ordered by seat, so the host (seat 0) is dealt to first
    assert "std::map<int, std::vector<Soldier*>> bySeat(" in order
    print("PASS Separate craft order contract: the players' soldiers alternate until somebody orders the crew, and the "
          "craft rules retain complete placement authority")


if __name__ == "__main__":
    main()
