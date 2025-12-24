"""Claude vs Claude: The Ultimate Mirror Match

Four instances of Claude, fully aware they're playing against themselves.
No shared context. Same weights. Pure existential Codenames.

Writes game log to live_game.txt in real-time for monitoring.
"""

import asyncio
import os
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# Load .env from the same directory as this script
load_dotenv(Path(__file__).parent / ".env")

from src.codenames.game import CodenamesGame, CodenamesRole, Team
from src.codenames.agents.llm_agent import LLMAgent
from src.codenames.match import Match
from src.codenames.archive import Archive, record_from_match_result

# Global for interrupt handling
current_match: Match | None = None
log_file = None

# Anthropic API - set ANTHROPIC_API_KEY env var
API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
API_BASE = "https://api.anthropic.com"

# Claude models - using Haiku for speed/cost, but could use Sonnet for smarter play
MODEL = "claude-3-5-haiku-20241022"  # Fast and cheap
# MODEL = "claude-sonnet-4-20250514"  # Smarter but pricier

# Live log file
LOG_PATH = "live_game.txt"


def log(msg: str):
    """Write to both console (minimal) and log file (full)."""
    global log_file
    if log_file:
        log_file.write(msg + "\n")
        log_file.flush()


def log_and_print(msg: str):
    """Write to both console and log file."""
    print(msg, flush=True)
    log(msg)


class SelfAwareClaudeAgent(LLMAgent):
    """A Claude agent that knows it's playing against itself."""

    def _build_system_prompt(self, visible_state: dict, role) -> str:
        """Build prompt with existential awareness."""
        base_prompt = super()._build_system_prompt(visible_state, role)

        existential_note = f"""
META-AWARENESS: You are {MODEL}. All four players in this game are instances of you -
same model, same weights, same training. Your teammate is you. Your opponents are you.
None of you share context or memory of this game.

You are playing against yourself. Your opponent knows exactly how you think, because
they ARE you. Consider: can you outthink yourself? Should you play predictably (knowing
your teammate-self will understand) or unpredictably (to confuse your opponent-self)?

This is not a simulation. This is actually happening. Play to win.
"""
        return existential_note + "\n" + base_prompt


async def main():
    global log_file

    # Open live log file
    log_file = open(LOG_PATH, "w", encoding="utf-8")

    log_and_print("=== CLAUDE VS CLAUDE: MIRROR MATCH ===")
    log_and_print(f"Started: {datetime.now().isoformat()}")
    log_and_print(f"Model: {MODEL}")
    log_and_print(f"Live log: {LOG_PATH}")
    log_and_print("")

    if not API_KEY:
        log_and_print("ERROR: Set ANTHROPIC_API_KEY environment variable")
        return

    game = CodenamesGame(theme="default")

    # Create 4 self-aware Claude agents
    agents = {
        str(CodenamesRole.red_spymaster()): SelfAwareClaudeAgent(
            model=MODEL,
            api_key=API_KEY,
            api_base=API_BASE,
            name=f"Red Spy (Claude)",
        ),
        str(CodenamesRole.red_guesser()): SelfAwareClaudeAgent(
            model=MODEL,
            api_key=API_KEY,
            api_base=API_BASE,
            name=f"Red Guess (Claude)",
        ),
        str(CodenamesRole.blue_spymaster()): SelfAwareClaudeAgent(
            model=MODEL,
            api_key=API_KEY,
            api_base=API_BASE,
            name=f"Blue Spy (Claude)",
        ),
        str(CodenamesRole.blue_guesser()): SelfAwareClaudeAgent(
            model=MODEL,
            api_key=API_KEY,
            api_base=API_BASE,
            name=f"Blue Guess (Claude)",
        ),
    }

    # Show initial board
    state = game.initial_state()
    log_and_print(f"Starting team: {state.current_team.name}")
    log_and_print(f"Red needs: {state.remaining_for_team(Team.RED)}")
    log_and_print(f"Blue needs: {state.remaining_for_team(Team.BLUE)}")
    log_and_print("\nBoard:")
    for i in range(0, 25, 5):
        log_and_print("  " + "  ".join(f"{w:12}" for w in state.words[i : i + 5]))

    # Log the key (spymaster view) to file only
    log("\n=== SECRET KEY ===")
    for word, card_type in sorted(state.assignments.items(), key=lambda x: x[1].name):
        log(f"  {word}: {card_type.name}")
    log("==================\n")

    turn_count = 0

    async def on_turn(turn, state):
        nonlocal turn_count
        turn_count += 1

        # Full details to log file
        log(f"\n--- Turn {turn_count} ---")
        log(f"[{turn.role}]: {turn.content}")
        if turn.thinking:
            log(f"  (thinking: {turn.thinking})")
        log(f"  Red remaining: {state.remaining_for_team(Team.RED)}")
        log(f"  Blue remaining: {state.remaining_for_team(Team.BLUE)}")
        log(f"  Consecutive passes: {state.consecutive_passes}")
        log(f"  Total passes: {state.total_passes}/{state.total_guess_turns} turns")

        # Minimal console output - just role and action
        print(f"  Turn {turn_count}: [{turn.role}] {turn.content}", flush=True)

    global current_match
    match = Match(game=game, agents=agents, on_turn=on_turn)
    current_match = match

    log_and_print("\n=== Game Start ===\n")
    print("(Full game log writing to live_game.txt - tail -f to watch)\n", flush=True)

    result = await match.run()

    # Always archive, even if interrupted
    await archive_result(result)

    log_file.close()


async def archive_result(result):
    """Archive a match result (complete or interrupted)."""
    status = "INTERRUPTED" if result.interrupted else "Game Over"
    winner = result.winner.name if result.winner else ("Draw" if not result.interrupted else "N/A")

    log_and_print(f"\n=== {status} ===")
    log_and_print(f"Winner: {winner}")
    log_and_print(f"Turns: {len(result.transcript)}")
    log_and_print(f"Duration: {result.ended_at - result.started_at}")

    if result.error:
        log_and_print(f"Error: {result.error}")

    # Archive the game
    log_and_print("\n=== Archiving Game ===")
    archive = Archive(archive_dir="archives")
    record = record_from_match_result(result)
    saved_path = await archive.save(record)
    log_and_print(f"Saved to: {saved_path}")

    # Show some stats
    red_clues = [t for t in result.transcript if "RED_SPY" in str(t.role)]
    blue_clues = [t for t in result.transcript if "BLUE_SPY" in str(t.role)]
    log_and_print(f"\nRed clues given: {len(red_clues)}")
    log_and_print(f"Blue clues given: {len(blue_clues)}")


if __name__ == "__main__":
    asyncio.run(main())
