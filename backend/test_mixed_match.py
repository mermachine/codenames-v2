"""Mixed-model match: Haiku 4.5 vs Mistral Small 3.2.

Both teams get the reasoning scaffold in their prompts (always-on now).
Neither has extended_thinking enabled — Haiku 4.5 doesn't have an extended
thinking variant exposed via OpenRouter at the moment, and Mistral Small
isn't a native reasoner. Both should reason in prose alongside their tool
calls; the OpenAI response capture should record that prose into the
thinking_log.

Both via OpenRouter so we only need one API key.
"""

import asyncio
import os
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

from src.codenames.game import CodenamesGame, CodenamesRole, Team
from src.codenames.agents.llm_agent import LLMAgent
from src.codenames.match import Match
from src.codenames.archive import Archive, record_from_match_result

API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
API_BASE = "https://openrouter.ai/api/v1"

HAIKU_MODEL = "anthropic/claude-haiku-4.5"
MISTRAL_MODEL = "mistralai/mistral-small-3.2-24b-instruct"

LOG_PATH = "live_mixed_game.txt"
log_file = None


def log(msg: str):
    if log_file:
        log_file.write(msg + "\n")
        log_file.flush()


def log_and_print(msg: str):
    print(msg, flush=True)
    log(msg)


def make_agent(model: str, name: str) -> LLMAgent:
    return LLMAgent(
        model=model,
        api_key=API_KEY,
        api_base=API_BASE,
        provider="openrouter",
        name=name,
        temperature=0.7,
        timeout=90.0,
    )


async def main():
    global log_file
    log_file = open(LOG_PATH, "w", encoding="utf-8")

    log_and_print("=== MIXED MATCH: HAIKU 4.5 vs MISTRAL SMALL 3.2 ===")
    log_and_print(f"Started: {datetime.now().isoformat()}")
    log_and_print(f"Red:  {HAIKU_MODEL}")
    log_and_print(f"Blue: {MISTRAL_MODEL}")
    log_and_print("")

    if not API_KEY:
        log_and_print("ERROR: Set OPENROUTER_API_KEY in .env")
        return

    game = CodenamesGame(theme="default")

    agents = {
        str(CodenamesRole.red_spymaster()):
            make_agent(HAIKU_MODEL, "Red Spy (Haiku)"),
        str(CodenamesRole.red_guesser()):
            make_agent(HAIKU_MODEL, "Red Guess (Haiku)"),
        str(CodenamesRole.blue_spymaster()):
            make_agent(MISTRAL_MODEL, "Blue Spy (Mistral)"),
        str(CodenamesRole.blue_guesser()):
            make_agent(MISTRAL_MODEL, "Blue Guess (Mistral)"),
    }

    state = game.initial_state()
    log_and_print(f"Starting team: {state.current_team.name}")
    log_and_print("\nBoard:")
    for i in range(0, 25, 5):
        log_and_print("  " + "  ".join(f"{w:12}" for w in state.words[i : i + 5]))

    log("\n=== SECRET KEY ===")
    for word, card_type in sorted(state.assignments.items(), key=lambda x: x[1].name):
        log(f"  {word}: {card_type.name}")
    log("==================\n")

    turn_count = 0

    async def on_turn(turn, state):
        nonlocal turn_count
        turn_count += 1
        log(f"\n--- Turn {turn_count} ---")
        log(f"[{turn.role}]: {turn.content}")
        if getattr(turn, "thinking", None):
            log(f"  (thinking: {turn.thinking})")
        log(f"  Red remaining: {state.remaining_for_team(Team.RED)}")
        log(f"  Blue remaining: {state.remaining_for_team(Team.BLUE)}")
        log(f"  Consecutive passes: {state.consecutive_passes}")
        print(f"  T{turn_count:3d} [{turn.role}] {turn.content}", flush=True)

    match = Match(game=game, agents=agents, on_turn=on_turn)
    log_and_print("\n=== Game Start ===\n")
    print(f"(Full log: tail -f {LOG_PATH})\n", flush=True)

    result = await match.run()

    status = "INTERRUPTED" if result.interrupted else "Game Over"
    winner = result.winner.name if result.winner else ("Draw" if not result.interrupted else "N/A")
    log_and_print(f"\n=== {status} ===")
    log_and_print(f"Winner: {winner}")
    log_and_print(f"Turns: {len(result.transcript)}")
    log_and_print(f"Duration: {result.ended_at - result.started_at}")
    if result.error:
        log_and_print(f"Error: {result.error}")

    archive = Archive(archive_dir="archives")
    saved = await archive.save(record_from_match_result(result))
    log_and_print(f"Archived: {saved}")

    log_file.close()


if __name__ == "__main__":
    asyncio.run(main())
