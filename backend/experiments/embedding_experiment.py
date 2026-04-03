"""
Embedding distance experiment — analyze spymaster clues against the board.

For each real clue in a game, we embed the clue word and all 25 board words,
then rank the board words by cosine similarity to the clue.
This tells us: did the spymaster's intended targets actually make sense
in embedding space?

Usage:
    PYTHONPATH=src python experiments/embedding_experiment.py
"""

import asyncio
import json
import os
import numpy as np
from pathlib import Path
from dotenv import load_dotenv
import httpx

load_dotenv()

# --- Config ---
MATCH_ID = "e87e62a8-e964-4f5f-b708-e1ca90737987"  # The YOU/MIRROR game
EMBEDDING_MODEL = "openai/text-embedding-3-small"
API_BASE = "https://openrouter.ai/api/v1"
API_KEY = os.getenv("OPENROUTER_API_KEY")


async def get_embeddings(texts: list[str]) -> list[list[float]]:
    """Get embeddings for a list of texts from OpenRouter."""
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{API_BASE}/embeddings",
            headers={"Authorization": f"Bearer {API_KEY}"},
            json={"model": EMBEDDING_MODEL, "input": texts},
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        # Sort by index to ensure order matches input
        sorted_data = sorted(data["data"], key=lambda x: x["index"])
        return [d["embedding"] for d in sorted_data]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity between two vectors."""
    a = np.array(a)
    b = np.array(b)
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def is_real_clue(role: str, content: str) -> bool:
    """Filter out PASS, FORFEIT, and other non-clue actions."""
    if "SPY" not in role:
        return False
    word = content.split()[0].upper()
    if word in ("PASS", "FORFEIT"):
        return False
    return True


def is_real_guess(role: str, content: str) -> bool:
    """Filter out PASS from guesses."""
    if "GUESS" not in role:
        return False
    return content.upper() != "PASS"


async def main():
    # Load the match
    from codenames.archive import Archive
    archive = Archive()
    record = await archive.load(MATCH_ID)
    if not record:
        print(f"Match {MATCH_ID} not found in archive!")
        return

    board_words = record.initial_state["words"]
    assignments = record.initial_state["assignments"]
    transcript = record.transcript

    print(f"Match: {MATCH_ID[:12]}...")
    print(f"Board: {', '.join(board_words)}")
    print()

    # Collect all real clue words
    clues = []
    for i, turn in enumerate(transcript):
        if is_real_clue(turn["role"], turn["content"]):
            parts = turn["content"].split()
            clue_word = parts[0]
            count = int(parts[1]) if len(parts) > 1 else 1
            team = "RED" if "RED" in turn["role"] else "BLUE"

            # Find the guesses that followed this clue
            guesses = []
            for j in range(i + 1, len(transcript)):
                t = transcript[j]
                if "SPY" in t["role"]:
                    break  # Next clue — stop
                if is_real_guess(t["role"], t["content"]):
                    guesses.append(t["content"])

            clues.append({
                "clue": clue_word,
                "count": count,
                "team": team,
                "guesses": guesses,
                "turn": i + 1,
            })

    print(f"Found {len(clues)} real clues to analyze\n")

    # Embed everything: all board words + all unique clue words
    clue_words = list(set(c["clue"] for c in clues))
    all_texts = board_words + clue_words

    print(f"Embedding {len(all_texts)} words ({len(board_words)} board + {len(clue_words)} clues)...")
    embeddings = await get_embeddings(all_texts)

    # Split back out
    board_embeddings = {word: emb for word, emb in zip(board_words, embeddings[:len(board_words)])}
    clue_embeddings = {word: emb for word, emb in zip(clue_words, embeddings[len(board_words):])}

    print("Done!\n")
    print("=" * 70)

    # Analyze each clue
    for clue_info in clues:
        clue = clue_info["clue"]
        team = clue_info["team"]
        count = clue_info["count"]
        guesses = clue_info["guesses"]
        turn = clue_info["turn"]

        clue_emb = clue_embeddings[clue]

        # Compute similarity to every board word
        similarities = {}
        for word in board_words:
            similarities[word] = cosine_similarity(clue_emb, board_embeddings[word])

        # Sort by similarity (highest first)
        ranked = sorted(similarities.items(), key=lambda x: x[1], reverse=True)

        # Print results
        print(f"\nTurn {turn}: {team} spymaster gives \"{clue}, {count}\"")
        if guesses:
            print(f"  Guessed: {', '.join(guesses)}")
        print(f"  Board ranking by similarity to \"{clue}\":")
        print()

        for rank, (word, sim) in enumerate(ranked, 1):
            card_type = assignments[word]
            # Mark the word's card type and whether it was guessed
            markers = []
            if card_type == team:
                markers.append("OWN")
            elif card_type == "ASSASSIN":
                markers.append("ASSASSIN!")
            elif card_type in ("RED", "BLUE"):
                markers.append(f"opponent")
            else:
                markers.append("neutral")

            if word in guesses:
                markers.append("GUESSED")

            marker_str = f"  [{', '.join(markers)}]"
            bar = "█" * int(sim * 40)
            print(f"  {rank:2d}. {word:12s}  {sim:.4f}  {bar}{marker_str}")

        print()
        print("-" * 70)


if __name__ == "__main__":
    asyncio.run(main())
