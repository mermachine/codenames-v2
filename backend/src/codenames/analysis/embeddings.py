"""
Embedding distance analysis for Codenames clues.

What this module does: given a spymaster's clue and the board state,
it produces *a view* of how the clue lands in embedding space —
which board words are most similar, where the targets fall, where
the assassin sits, etc.

What this module does NOT do: judge whether a clue or guess was
"correct" or "optimal". The embedding view is one perspective among
several; the LLM agents bring their own reasoning (including things
embeddings don't capture — context, pragmatic inference, theory of
mind about their teammate's guess-order intuition). The interesting
research signal is the *gap* between what the embedding view suggests
and what the agent actually did, especially when the agent's non-
embedding-optimal choice still worked. That gap is evidence of
reasoning happening above the lexical-similarity layer.

So: treat every metric here as a measurement of a baseline, not a
grade on the player. "target_avg_rank" is "where the embeddings put
the spymaster's declared targets," not "how well the spymaster played."

Two similarity views are computed:

  - raw cosine similarity — what the embedding model literally thinks
    about each (clue, board_word) pair. Useful for absolute questions
    ("is this pair close at all?") but biased toward words that are
    close to *everything* (promiscuous concepts like SPACE).

  - discriminative z-score — for each board word, subtract its mean
    similarity to the other 24 board words and divide by the std.
    This answers the more pointed question: "given this game's
    specific semantic neighborhood, how unusually strong is this
    connection?" A promiscuous word has a high baseline, so a single
    match has to clear a much higher bar to stand out. The reference
    set is the other board words on purpose — that's the frame the
    agent is actually playing in, so the measurement reflects the
    agent's epistemic position. See commit history / experiments/
    discriminative_similarity.py for the validation that produced this
    choice.

Per-word metrics live on WordScore (similarity + adjusted_similarity).
Per-clue aggregate metrics on ClueAnalysis have both raw and adjusted
variants where it makes sense.
"""

import os
from dataclasses import dataclass, field

import httpx
import numpy as np
from dotenv import load_dotenv

load_dotenv()


@dataclass
class WordScore:
    """A board word's similarity to a clue, under two views.

    `similarity` is raw cosine similarity — the embedding model's
    literal pair distance. `adjusted_similarity` is the z-score of
    that similarity against the word's mean/std similarity to the
    *other board words*, so it captures "unusually close for this
    word, in this game's semantic neighborhood" rather than raw
    closeness. The two answer different questions and both are
    meaningful. `rank` orders by raw similarity, `adjusted_rank`
    orders by the z-score.
    """

    word: str
    similarity: float
    rank: int
    card_type: str  # RED, BLUE, NEUTRAL, ASSASSIN
    is_target: bool = False
    was_guessed: bool = False
    adjusted_similarity: float | None = None  # z-score against board self-baseline
    adjusted_rank: int | None = None  # rank when sorted by adjusted_similarity
    baseline_mean: float | None = None  # word's mean sim to other board words
    baseline_std: float | None = None  # word's std of sim to other board words


@dataclass
class ClueAnalysis:
    """A view of a single spymaster clue in embedding space.

    Every "metric" field here is a measurement of the embedding view,
    not a verdict on the player. See module docstring. The fields come
    in pairs: a raw variant (based on cosine similarity) and an adjusted
    variant (based on the self-baseline z-score). They answer different
    questions and neither is authoritative.
    """

    clue: str
    count: int
    team: str
    targets: list[str] | None  # declared targets (None for old games)
    guesses: list[str]  # what the guesser actually picked

    # Scores for every board word under both views. `board_ranking` is
    # sorted by raw similarity; each WordScore carries both raw and
    # adjusted values, so the adjusted ordering is recoverable by
    # sorting on `adjusted_rank`.
    board_ranking: list[WordScore] = field(default_factory=list)

    # Raw-cosine view of the declared targets / assassin
    target_avg_similarity: float | None = None
    target_avg_rank: float | None = None
    assassin_similarity: float | None = None
    assassin_rank: int | None = None
    safety_gap: float | None = None  # worst_target_sim - nearest_danger_sim
    tightness: float | None = None  # worst_target_sim - best_non_target_sim

    # Discriminative z-score view of the same things. Higher = the
    # targets stand out more against the per-word baseline. Useful for
    # asking "did the clue point specifically at the targets, or was
    # it just generally close to a lot of things?"
    target_avg_adjusted: float | None = None
    target_avg_adjusted_rank: float | None = None
    assassin_adjusted: float | None = None
    assassin_adjusted_rank: int | None = None
    adjusted_safety_gap: float | None = None
    adjusted_tightness: float | None = None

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

    def _compute_self_baselines(
        self,
        board_words: list[str],
        board_embeddings: dict[str, list[float]],
    ) -> dict[str, tuple[float, float]]:
        """For each board word, compute (mean, std) of its cosine similarity
        to the *other* 24 board words. This is the self-baseline the z-score
        uses — see module docstring for why the other board words are the
        right reference frame rather than an external corpus.

        For a 25-word board this is 25 * 24 / 2 = 300 cosine computations,
        done in pure numpy. Cheap.
        """
        # Stack into a single matrix for vectorized cosine
        words = list(board_words)
        mat = np.array([board_embeddings[w] for w in words])  # shape (25, D)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        normed = mat / norms
        sim_matrix = normed @ normed.T  # (25, 25), symmetric, diag ≈ 1
        # Zero out self-similarity, then use masked stats
        stats: dict[str, tuple[float, float]] = {}
        for i, w in enumerate(words):
            row = np.delete(sim_matrix[i], i)  # drop self
            stats[w] = (float(row.mean()), float(row.std(ddof=1)))
        return stats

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
        """Analyze a single clue against the board, under both views.

        Produces raw-similarity AND discriminative-z-score rankings of the
        board, plus per-view metrics for where the targets/assassin fall.
        Remember: these are measurements of the embedding perspective, not
        judgments of the player (see module docstring).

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

        # Compute per-board-word baseline stats once (cheap; ~300 cosines)
        baselines = self._compute_self_baselines(board_words, board_embeddings)

        # Build per-word scores with both raw similarity and adjusted z-score
        scores: list[WordScore] = []
        for word in board_words:
            sim = self.cosine_similarity(clue_embedding, board_embeddings[word])
            mean, std = baselines[word]
            adj = (sim - mean) / std if std > 0 else 0.0
            scores.append(WordScore(
                word=word,
                similarity=sim,
                rank=0,  # filled below
                card_type=assignments[word],
                is_target=targets is not None and word in targets,
                was_guessed=word in guesses,
                adjusted_similarity=adj,
                baseline_mean=mean,
                baseline_std=std,
            ))

        # Rank by raw similarity (primary ordering on board_ranking)
        scores.sort(key=lambda s: s.similarity, reverse=True)
        for i, score in enumerate(scores):
            score.rank = i + 1

        # Compute adjusted ranks without re-sorting the returned list
        adj_sorted = sorted(scores, key=lambda s: s.adjusted_similarity or 0.0, reverse=True)
        for i, score in enumerate(adj_sorted):
            score.adjusted_rank = i + 1

        # Build analysis shell
        analysis = ClueAnalysis(
            clue=clue,
            count=count,
            team=team,
            targets=targets,
            guesses=guesses,
            board_ranking=scores,
            embedding_model=self.model,
        )

        # Partition for metric computation
        target_scores = [s for s in scores if s.is_target]
        non_target_scores = [s for s in scores if not s.is_target]
        assassin_scores = [s for s in scores if s.card_type == "ASSASSIN"]
        opponent_team = "BLUE" if team == "RED" else "RED"
        danger_scores = [s for s in scores if s.card_type in ("ASSASSIN", opponent_team)]

        # --- Raw-similarity view ---
        if target_scores:
            analysis.target_avg_similarity = sum(s.similarity for s in target_scores) / len(target_scores)
            analysis.target_avg_rank = sum(s.rank for s in target_scores) / len(target_scores)

            worst_target_sim = min(s.similarity for s in target_scores)
            if non_target_scores:
                best_non_target_sim = max(s.similarity for s in non_target_scores)
                analysis.tightness = worst_target_sim - best_non_target_sim

        if assassin_scores:
            assassin = assassin_scores[0]
            analysis.assassin_similarity = assassin.similarity
            analysis.assassin_rank = assassin.rank

        if target_scores and danger_scores:
            worst_target_sim = min(s.similarity for s in target_scores)
            nearest_danger_sim = max(s.similarity for s in danger_scores)
            analysis.safety_gap = worst_target_sim - nearest_danger_sim

        # --- Discriminative z-score view ---
        if target_scores:
            adj_vals = [s.adjusted_similarity or 0.0 for s in target_scores]
            analysis.target_avg_adjusted = sum(adj_vals) / len(adj_vals)
            adj_ranks = [s.adjusted_rank or 0 for s in target_scores]
            analysis.target_avg_adjusted_rank = sum(adj_ranks) / len(adj_ranks)

            worst_target_adj = min(adj_vals)
            if non_target_scores:
                best_non_target_adj = max(
                    (s.adjusted_similarity or 0.0) for s in non_target_scores
                )
                analysis.adjusted_tightness = worst_target_adj - best_non_target_adj

        if assassin_scores:
            assassin = assassin_scores[0]
            analysis.assassin_adjusted = assassin.adjusted_similarity
            analysis.assassin_adjusted_rank = assassin.adjusted_rank

        if target_scores and danger_scores:
            worst_target_adj = min((s.adjusted_similarity or 0.0) for s in target_scores)
            nearest_danger_adj = max((s.adjusted_similarity or 0.0) for s in danger_scores)
            analysis.adjusted_safety_gap = worst_target_adj - nearest_danger_adj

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
        """Pretty-print a clue analysis for terminal output.

        Shows both the raw-similarity view and the discriminative
        z-score view. Remember the framing: these are measurements of
        the embedding perspective on this clue, not grades on the
        player. The interesting information is often in the *gap*
        between what the embeddings suggest and what the agents did.
        """
        lines = []
        lines.append(f'{analysis.team} spymaster: "{analysis.clue}, {analysis.count}"')

        if analysis.targets:
            lines.append(f"  Intended targets: {', '.join(analysis.targets)}")
        if analysis.guesses:
            lines.append(f"  Actual guesses: {', '.join(analysis.guesses)}")

        lines.append("")
        lines.append("  [Raw cosine view]")
        if analysis.target_avg_similarity is not None:
            lines.append(f"    target avg sim:  {analysis.target_avg_similarity:.4f}  (rank {analysis.target_avg_rank:.1f})")
        if analysis.tightness is not None:
            lines.append(f"    tightness:       {analysis.tightness:+.4f}")
        if analysis.safety_gap is not None:
            lines.append(f"    safety gap:      {analysis.safety_gap:+.4f}")
        if analysis.assassin_rank is not None:
            lines.append(f"    assassin:        rank #{analysis.assassin_rank}  sim {analysis.assassin_similarity:.4f}")

        lines.append("")
        lines.append("  [Discriminative z-score view — relative to each word's self-baseline]")
        if analysis.target_avg_adjusted is not None:
            lines.append(f"    target avg z:    {analysis.target_avg_adjusted:+.4f}  (rank {analysis.target_avg_adjusted_rank:.1f})")
        if analysis.adjusted_tightness is not None:
            lines.append(f"    adj tightness:   {analysis.adjusted_tightness:+.4f}")
        if analysis.adjusted_safety_gap is not None:
            lines.append(f"    adj safety gap:  {analysis.adjusted_safety_gap:+.4f}")
        if analysis.assassin_adjusted_rank is not None:
            lines.append(f"    assassin:        rank #{analysis.assassin_adjusted_rank}  z {analysis.assassin_adjusted:+.4f}")

        lines.append("")
        lines.append("  Board ranking (raw cosine order; adjusted rank in brackets):")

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
            adj_str = ""
            if score.adjusted_similarity is not None:
                adj_str = f"  adj z={score.adjusted_similarity:+.2f} (#{score.adjusted_rank})"
            lines.append(
                f"  {score.rank:2d}. {score.word:12s}  {score.similarity:.4f}  {bar}{adj_str}{marker_str}"
            )

        return "\n".join(lines)
