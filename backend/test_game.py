"""Quick test script to verify game logic works."""

import asyncio
from src.codenames.game import CodenamesGame, CodenamesRole, Team, Phase
from src.codenames.agents import RandomAgent
from src.codenames.match import Match
from src.codenames.archive import Archive, record_from_match_result


async def main():
    print("=== Codenames v2 Test ===\n")

    # Create game with themed wordlist
    game = CodenamesGame(theme="default")
    state = game.initial_state()

    print(f"Board words: {state.words[:5]}... (25 total)")
    print(f"Starting team: {state.current_team.name}")
    print(f"Red cards: {state.remaining_for_team(Team.RED)}")
    print(f"Blue cards: {state.remaining_for_team(Team.BLUE)}")

    # Test visible state
    red_spy = CodenamesRole.red_spymaster()
    red_guess = CodenamesRole.red_guesser()

    spy_view = game.visible_state(state, red_spy)
    guess_view = game.visible_state(state, red_guess)

    print(f"\nSpymaster can see key: {'key' in spy_view}")
    print(f"Guesser can see key: {'key' in guess_view}")

    # Run a quick match with random agents
    print("\n=== Running Random vs Random Match ===\n")

    agents = {
        str(CodenamesRole.red_spymaster()): RandomAgent(name="RedSpy"),
        str(CodenamesRole.red_guesser()): RandomAgent(name="RedGuess"),
        str(CodenamesRole.blue_spymaster()): RandomAgent(name="BlueSpy"),
        str(CodenamesRole.blue_guesser()): RandomAgent(name="BlueGuess"),
    }

    async def on_turn(turn, state):
        print(f"[{turn.role}]: {turn.content}")

    match = Match(game=game, agents=agents, on_turn=on_turn)
    result = await match.run()

    print(f"\n=== Game Over ===")
    print(f"Winner: {result.winner.name if result.winner else 'None'}")
    print(f"Turns: {len(result.transcript)}")
    print(f"Duration: {result.ended_at - result.started_at}")

    # Archive the game
    print("\n=== Archiving Game ===")
    archive = Archive(archive_dir="archives")
    record = record_from_match_result(result)
    saved_path = await archive.save(record)
    print(f"Saved to: {saved_path}")

    # List archived games
    recent = await archive.list_recent(5)
    print(f"\nRecent games: {len(recent)}")
    for entry in recent:
        print(f"  - {entry['match_id'][:8]}... | {entry['winner']} won | {entry['turns']} turns")


if __name__ == "__main__":
    asyncio.run(main())
