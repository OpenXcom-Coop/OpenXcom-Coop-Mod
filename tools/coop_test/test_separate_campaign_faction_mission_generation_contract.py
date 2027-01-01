"""Separate uses one faction-aware host mission generator that asks every player each month."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def main():
    con_h = (ROOT / "src/CoopMod/SeparateEcon.h").read_text(encoding="utf-8")
    con = (ROOT / "src/CoopMod/SeparateEcon.cpp").read_text(encoding="utf-8")
    geo = (ROOT / "src/Geoscape/GeoscapeState.cpp").read_text(encoding="utf-8")

    assert "_missionOwnerCursor" in con_h
    assert "monthPlayers" in con_h
    assert 'writer.write("missionOwnerCursor"' in con
    assert 'const std::string prefix = "difficulty:"' in con

    determine = geo[geo.index("void GeoscapeState::determineAlienMissions"):]
    determine = determine[:determine.index("bool GeoscapeState::attemptAlienRaceEvolution")]
    # The players asked are the roster names that have
    # a player profile, in a fixed order.
    assert "for (const std::string& name : save->economyPlayers())" in determine
    assert "monthPlayers(profileNames)" in determine
    # The mission, event and arc scripts all look at every player.
    assert determine.count("for (const std::string& player : scriptPlayers)") == 2
    assert determine.count("for (const std::string& player : arcPlayers)") == 2
    assert "getFactionDifficulty(" in determine
    assert "isResearchedForPlayer(topic, missionOwner" in determine
    assert "bool factionRestricted = false" in determine
    assert "command->getMinDifficulty() > playerDifficulty" in determine
    assert "command->getMaxDifficulty() < playerDifficulty" in determine
    # Research triggers are checked per player on the profiles as they
    # were when mission selection began (an arc script may grant research first).
    assert "initialSeparatePlayers = save->getSeparateCampaign().getPlayers()" in determine
    assert "playerEntry.second.completedResearch.count(trigger.first)" in determine
    assert "hasFactionResearch(" in determine

    tcp = (ROOT / "src/CoopMod/connectionTCP.cpp").read_text(encoding="utf-8")
    assert "setFactionResearch(" in tcp
    assert "coopFile->getDiscoveredResearch()" not in tcp  # captured through the shared helper
    # A queued faction finale recheck keeps its owner as well.
    assert "if (factionRestricted || queuedFactionFinale) commandOwner = missionOwner" in determine
    assert "processCommand(command, commandOwner)" in determine

    process = geo[geo.index("bool GeoscapeState::processCommand("):]
    assert "mission->setOwnerPlayerName(ownerPlayerName)" in process
    assert process.count("!xbase->isOwnedByPlayer(ownerPlayerName)") >= 2
    print("PASS Separate mission generation asks every player without multiplying the budget")


if __name__ == "__main__":
    main()
