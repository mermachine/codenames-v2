"""Test LLM agents playing Codenames via OpenRouter."""

import asyncio
from src.codenames.game import CodenamesGame, CodenamesRole, Team
from src.codenames.agents import LLMAgent
from src.codenames.match import Match
from src.codenames.archive import Archive, record_from_match_result

import os

# OpenRouter API - set OPENROUTER_API_KEY env var
API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
API_BASE = "https://openrouter.ai/api"

# Models - free tier (non-Google to avoid upstream rate limits)
MODELS = {
    "deepseek": "deepseek/deepseek-r1-distill-llama-70b:free",
    "llama": "meta-llama/llama-4-maverick:free",
    "mistral": "mistralai/mistral-small-3.1-24b-instruct:free",
    "qwen": "qwen/qwen3-4b:free",
}


async def main():
    print("=== Codenames LLM Test ===\n", flush=True)

    # Use a free non-Google model
    model = MODELS["mistral"]  # Works!
    print(f"Using model: {model}", flush=True)

    game = CodenamesGame(theme="default")

    # Create agents - same model for simplicity, but different instances
    model_short = model.split("/")[-1].split(":")[0]  # e.g. "qwen3-4b"
    agents = {
        str(CodenamesRole.red_spymaster()): LLMAgent(
            model=model,
            api_key=API_KEY,
            api_base=API_BASE,
            name=f"Red Spy ({model_short})",
        ),
        str(CodenamesRole.red_guesser()): LLMAgent(
            model=model,
            api_key=API_KEY,
            api_base=API_BASE,
            name=f"Red Guess ({model_short})",
        ),
        str(CodenamesRole.blue_spymaster()): LLMAgent(
            model=model,
            api_key=API_KEY,
            api_base=API_BASE,
            name=f"Blue Spy ({model_short})",
        ),
        str(CodenamesRole.blue_guesser()): LLMAgent(
            model=model,
            api_key=API_KEY,
            api_base=API_BASE,
            name=f"Blue Guess ({model_short})",
        ),
    }

    # Show initial board
    state = game.initial_state()
    print(f"Starting team: {state.current_team.name}")
    print(f"Red needs: {state.remaining_for_team(state.current_team)}")
    print(f"Blue needs: {state.remaining_for_team(state.current_team)}")
    print("\nBoard:")
    for i in range(0, 25, 5):
        print("  " + "  ".join(state.words[i : i + 5]))
    print()

    async def on_turn(turn, state):
        print(f"[{turn.role}]: {turn.content}", flush=True)
        if turn.thinking:
            print(f"  (thinking: {turn.thinking[:100]}...)" if len(turn.thinking) > 100 else f"  (thinking: {turn.thinking})", flush=True)

    match = Match(game=game, agents=agents, on_turn=on_turn)

    print("=== Game Start ===\n", flush=True)
    result = await match.run()

    # Always archive, even if interrupted
    status = "INTERRUPTED" if result.interrupted else "Game Over"
    winner = result.winner.name if result.winner else ("Draw" if not result.interrupted else "N/A")

    print(f"\n=== {status} ===")
    print(f"Winner: {winner}")
    print(f"Turns: {len(result.transcript)}")
    print(f"Duration: {result.ended_at - result.started_at}")

    if result.error:
        print(f"Error: {result.error}")

    # Archive the game
    print("\n=== Archiving Game ===")
    archive = Archive(archive_dir="archives")
    record = record_from_match_result(result)
    saved_path = await archive.save(record)
    print(f"Saved to: {saved_path}")


if __name__ == "__main__":
    asyncio.run(main())
