"""
Embedding distance analysis for Codenames clues.

Given a spymaster's clue and the board state, computes how well
the clue maps to its intended targets vs the rest of the board
in embedding space.

Metrics:
  - safety: how far the assassin & opponent cards are from the clue
            relative to the targets (higher = safer clue)
  - tightness: how clustered the intended targets are around the clue
               vs the nearest non-target (higher = more precise clue)
  - board_ranking: every board word ranked by similarity to the clue
  - target_ranks: where the intended targets fall in the ranking
  - guess_ranks: where the actual guesses fall in the ranking
"""

import os
from dataclasses import dataclass, field

import httpx
import numpy as np
from dotenv import load_dotenv

load_dotenv()


@dataclass
class WordScore:
    """A board word's similarity to a clue."""

    word: str
    similarity: float
    rank: int
    card_type: str  # RED, BLUE, NEUTRAL, ASSASSIN
    is_target: bool = False
    was_guessed: bool = False


@dataclass
class ClueAnalysis:
    """Analysis of a single spymaster clue."""

    clue: str
    count: int
    team: str
    targets: list[str] | None  # declared targets (None for old games)
    guesses: list[str]  # what the guesser actually picked

    # Metrics
    board_ranking: list[WordScore] = field(default_factory=list)

    # Computed scores (filled after ranking)
    target_avg_similarity: float | None = None
    target_avg_rank: float | None = None
    assassin_similarity: float | None = None
    assassin_rank: int | None = None
    safety_gap: float | None = None  # distance between worst target and nearest danger
    tightness: float | None = None  # gap between last target and first non-target

    # Embedding model used
    embedding_model: str = ""


@dataclass
class TurnAnalysis:
    """Analysis results for one or more clue turns in a game."""

    match_id: str
    embedding_model: str
    clues: list[ClueAnalysis] = field(default_factory=list)


class EmbeddingAnalyzer:
    """Analyzes clue quality using embedding distance."""

    def __init__(
        self,
        model: str = "openai/text-embedding-3-small",
        api_base: str = "https://openrouter.ai/api/v1",
        api_key: str | None = None,
    ):
        self.model = model
        self.api_base = api_base
        self.api_key = api_key or os.getenv("OPENROUTER_API_KEY")

    async def get_embeddings(self, texts: list[str]) -> dict[str, list[float]]:
        """Embed a list of texts. Returns {text: embedding_vector}."""
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{self.api_base}/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "input": texts},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            sorted_data = sorted(data["data"], key=lambda x: x["index"])
            return {text: d["embedding"] for text, d in zip(texts, sorted_data)}

    def cosine_similarity(self, a: list[float], b: list[float]) -> float:
        """Cosine similarity between two vectors."""
        a_arr = np.array(a)
        b_arr = np.array(b)
        return float(np.dot(a_arr, b_arr) / (np.linalg.norm(a_arr) * np.linalg.norm(b_arr)))

    async def analyze_clue(
        self,
        clue: str,
        count: int,
        team: str,
        board_words: list[str],
        assignments: dict[str, str],
        targets: list[str] | None = None,
        guesses: list[str] | None = None,
        board_embeddings: dict[str, list[float]] | None = None,
    ) -> ClueAnalysis:
        """Analyze a single clue against the board.

        If board_embeddings is provided, reuses them (avoids re-embedding
        the same board for every clue in a game). Otherwise fetches them.
        """
        guesses = guesses or []

        # Get embeddings — reuse board embeddings if provided
        if board_embeddings is None:
            all_texts = board_words + [clue]
            embeddings = await self.get_embeddings(all_texts)
            board_embeddings = {w: embeddings[w] for w in board_words}
            clue_embedding = embeddings[clue]
        else:
            clue_embeddings = await self.get_embeddings([clue])
            clue_embedding = clue_embeddings[clue]

        # Compute similarity to every board word
        scores: list[WordScore] = []
        for word in board_words:
            sim = self.cosine_similarity(clue_embedding, board_embeddings[word])
            scores.append(WordScore(
                word=word,
                similarity=sim,
                rank=0,  # filled below
                card_type=assignments[word],
                is_target=targets is not None and word in targets,
                was_guessed=word in guesses,
            ))

        # Rank by similarity (highest first)
        scores.sort(key=lambda s: s.similarity, reverse=True)
        for i, score in enumerate(scores):
            score.rank = i + 1

        # Build analysis
        analysis = ClueAnalysis(
            clue=clue,
            count=count,
            team=team,
            targets=targets,
            guesses=guesses,
            board_ranking=scores,
            embedding_model=self.model,
        )

        # Compute metrics
        target_scores = [s for s in scores if s.is_target]
        non_target_scores = [s for s in scores if not s.is_target]
        assassin_scores = [s for s in scores if s.card_type == "ASSASSIN"]
        opponent_team = "BLUE" if team == "RED" else "RED"
        danger_scores = [s for s in scores if s.card_type in ("ASSASSIN", opponent_team)]

        if target_scores:
            analysis.target_avg_similarity = sum(s.similarity for s in target_scores) / len(target_scores)
            analysis.target_avg_rank = sum(s.rank for s in target_scores) / len(target_scores)

            # Tightness: gap between the worst target and the best non-target
            worst_target_sim = min(s.similarity for s in target_scores)
            if non_target_scores:
                best_non_target_sim = max(s.similarity for s in non_target_scores)
                analysis.tightness = worst_target_sim - best_non_target_sim

        if assassin_scores:
            assassin = assassin_scores[0]
            analysis.assassin_similarity = assassin.similarity
            analysis.assassin_rank = assassin.rank

        # Safety gap: distance between worst target and nearest danger
        if target_scores and danger_scores:
            worst_target_sim = min(s.similarity for s in target_scores)
            nearest_danger_sim = max(s.similarity for s in danger_scores)
            analysis.safety_gap = worst_target_sim - nearest_danger_sim

        return analysis

    async def analyze_game(
        self,
        match_id: str,
        board_words: list[str],
        assignments: dict[str, str],
        transcript: list[dict],
        turn_index: int | None = None,
    ) -> TurnAnalysis:
        """Analyze clues from a game (or a single turn if turn_index is specified).

        Args:
            match_id: the match ID
            board_words: the 25 board words
            assignments: word -> card type mapping
            transcript: list of turn dicts with role, content, targets
            turn_index: if set, only analyze this specific turn (0-based)
        """
        # Embed all board words once
        board_embeddings = await self.get_embeddings(board_words)

        # Extract clue turns to analyze
        clue_turns = []
        for i, turn in enumerate(transcript):
            if turn_index is not None and i != turn_index:
                continue

            role = turn["role"]
            content = turn["content"]

            if "SPY" not in role:
                continue

            # Skip PASS and FORFEIT
            word = content.split()[0].upper()
            if word in ("PASS", "FORFEIT"):
                continue

            # Parse clue
            parts = content.split()
            clue_word = parts[0].rstrip(",")  # handle "WORD," format
            count_str = parts[1] if len(parts) > 1 else "1"
            try:
                count = int(count_str)
            except ValueError:
                count = 1

            team = "RED" if "RED" in role else "BLUE"
            targets = turn.get("targets")

            # Collect guesses that followed this clue
            guesses = []
            for j in range(i + 1, len(transcript)):
                t = transcript[j]
                if "SPY" in t["role"]:
                    break
                if "GUESS" in t["role"] and t["content"].upper() != "PASS":
                    guesses.append(t["content"])

            clue_turns.append((clue_word, count, team, targets, guesses))

        # Analyze each clue (reusing board embeddings)
        result = TurnAnalysis(match_id=match_id, embedding_model=self.model)

        for clue_word, count, team, targets, guesses in clue_turns:
            analysis = await self.analyze_clue(
                clue=clue_word,
                count=count,
                team=team,
                board_words=board_words,
                assignments=assignments,
                targets=targets,
                guesses=guesses,
                board_embeddings=board_embeddings,
            )
            result.clues.append(analysis)

        return result

    def format_analysis(self, analysis: ClueAnalysis) -> str:
        """Pretty-print a clue analysis for terminal output."""
        lines = []
        lines.append(f'{analysis.team} spymaster: "{analysis.clue}, {analysis.count}"')

        if analysis.targets:
            lines.append(f"  Intended targets: {', '.join(analysis.targets)}")
        if analysis.guesses:
            lines.append(f"  Actual guesses: {', '.join(analysis.guesses)}")

        lines.append("")

        if analysis.target_avg_similarity is not None:
            lines.append(f"  Target avg similarity: {analysis.target_avg_similarity:.4f}")
            lines.append(f"  Target avg rank: {analysis.target_avg_rank:.1f}")
        if analysis.tightness is not None:
            tight_label = "tight" if analysis.tightness > 0 else "LEAKY"
            lines.append(f"  Tightness: {analysis.tightness:+.4f} ({tight_label})")
        if analysis.safety_gap is not None:
            safe_label = "safe" if analysis.safety_gap > 0 else "RISKY"
            lines.append(f"  Safety gap: {analysis.safety_gap:+.4f} ({safe_label})")
        if analysis.assassin_rank is not None:
            lines.append(f"  Assassin rank: #{analysis.assassin_rank} (sim: {analysis.assassin_similarity:.4f})")

        lines.append("")
        lines.append("  Board ranking:")

        for score in analysis.board_ranking:
            markers = []
            if score.is_target:
                markers.append("TARGET")
            if score.was_guessed:
                markers.append("GUESSED")
            if score.card_type == "ASSASSIN":
                markers.append("ASSASSIN!")
            elif score.card_type == analysis.team:
                markers.append("own")
            elif score.card_type in ("RED", "BLUE"):
                markers.append("opponent")
            else:
                markers.append("neutral")

            bar = "█" * int(score.similarity * 40)
            marker_str = f"  [{', '.join(markers)}]"
            lines.append(f"  {score.rank:2d}. {score.word:12s}  {score.similarity:.4f}  {bar}{marker_str}")

        return "\n".join(lines)
