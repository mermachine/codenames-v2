"""Discriminative-similarity exploration.

Question: does z-scoring each board word's cosine similarity against a
fixed reference corpus produce a better "meaningful closeness" score than
raw cosine? The hypothesis is that promiscuous words like SPACE — which
are close to almost any concept — should have high baseline similarity
and wide std, so any specific connection has to be very strong to stand
out above the noise. Words with narrow semantic range (MIRROR, CURRENT)
should have low baseline and tight std, so real connections pop.

Test corpus: match e480bd2b, where SPACE is the assassin and every clue
is a general concept (FLOW, REFLECTION, WEATHER, NATURE, ...) with no
specific space connection. Under raw cosine, SPACE consistently ranks
near the top. If the z-score version works, it should push SPACE down
for these clues while leaving the real targets near the top.

Not in the library yet — this is a probe, not production. If the signal
is there, promote to EmbeddingAnalyzer as an `adjusted_similarity` field.

Usage:
    cd backend && .venv/bin/python experiments/discriminative_similarity.py
"""

import asyncio
import os
import statistics
from pathlib import Path

import httpx
import numpy as np
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

from src.codenames.archive import Archive
from src.codenames.game.words import get_word_list

MATCH_ID = "e480bd2b-6af8-453a-bd24-4a859db7dcb1"  # SPACE=ASSASSIN match
EMBEDDING_MODEL = "openai/text-embedding-3-small"
API_BASE = "https://openrouter.ai/api/v1"
API_KEY = os.getenv("OPENROUTER_API_KEY")


async def get_embeddings(texts: list[str]) -> dict[str, np.ndarray]:
    """Batch-embed texts. Returns {text: np.ndarray}."""
    # OpenRouter / OpenAI embeddings accept large batches; 150ish is fine.
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{API_BASE}/embeddings",
            headers={"Authorization": f"Bearer {API_KEY}"},
            json={"model": EMBEDDING_MODEL, "input": texts},
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        sorted_data = sorted(data["data"], key=lambda x: x["index"])
        return {t: np.array(d["embedding"]) for t, d in zip(texts, sorted_data)}


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def compute_word_stats(
    board_words: list[str],
    embeddings: dict[str, np.ndarray],
    reference: list[str],
    exclude_self: bool = True,
) -> dict[str, tuple[float, float]]:
    """For each board word, return (mean_sim_to_ref, std_sim_to_ref).

    Two useful reference-set shapes:
      - Pool baseline: reference = DEFAULT_WORDS minus board-word overlap
        (captures "how promiscuous is this word in general")
      - Self baseline: reference = the *other* board words
        (captures "how promiscuous is this word relative to this specific game's
        semantic neighborhood — the one the agent can actually see")
    """
    stats: dict[str, tuple[float, float]] = {}
    for w in board_words:
        ref_filtered = [r for r in reference if not (exclude_self and r == w)]
        sims = [cosine(embeddings[w], embeddings[r]) for r in ref_filtered]
        stats[w] = (statistics.mean(sims), statistics.stdev(sims))
    return stats


def rank_board(
    clue: str,
    board_words: list[str],
    embeddings: dict[str, np.ndarray],
    stats: dict[str, tuple[float, float]] | None = None,
) -> list[tuple[str, float, float | None]]:
    """Return list of (word, raw_sim, z_score_or_None) sorted by raw sim desc."""
    clue_emb = embeddings[clue]
    results = []
    for w in board_words:
        raw = cosine(clue_emb, embeddings[w])
        if stats is not None:
            mean, std = stats[w]
            z = (raw - mean) / std if std > 0 else 0.0
        else:
            z = None
        results.append((w, raw, z))
    results.sort(key=lambda r: r[1], reverse=True)
    return results


def format_rank_side_by_side(
    raw_rank: list[tuple[str, float, float | None]],
    z_rank: list[tuple[str, float, float]],
    assignments: dict[str, str],
    targets: list[str],
    team: str,
    top: int = 10,
) -> str:
    """Print two rankings side by side for visual comparison."""
    lines = []
    header = f"  {'RAW':^36s}  |  {'Z-SCORE (adjusted)':^36s}"
    lines.append(header)
    lines.append("  " + "-" * 34 + "  |  " + "-" * 34)

    def mark(word: str) -> str:
        t = assignments[word]
        m = []
        if word in targets:
            m.append("★")
        if t == "ASSASSIN":
            m.append("☠")
        elif t == team:
            m.append("+")
        elif t in ("RED", "BLUE"):
            m.append("-")
        else:
            m.append(".")
        return "".join(m)

    for i in range(top):
        rw, rs, _ = raw_rank[i]
        zw, _, zv = z_rank[i]
        lines.append(
            f"  {i+1:2d}. {mark(rw):3s} {rw:12s} {rs:.4f}  |  "
            f"{i+1:2d}. {mark(zw):3s} {zw:12s} z={zv:+.2f}"
        )
    return "\n".join(lines)


def rank_of(word: str, ranking: list[tuple[str, float, float | None]]) -> int:
    for i, r in enumerate(ranking):
        if r[0] == word:
            return i + 1
    return -1


async def main():
    if not API_KEY:
        print("ERROR: OPENROUTER_API_KEY not set")
        return

    archive = Archive(archive_dir="archives")
    record = await archive.load(MATCH_ID)
    if not record:
        print(f"Match {MATCH_ID} not found in archive")
        return

    board_words = record.initial_state["words"]
    assignments = record.initial_state["assignments"]
    transcript = record.transcript

    # Extract clues with their targets
    clues = []
    for t in transcript:
        if "SPY" not in t["role"]:
            continue
        first = t["content"].split()[0].upper().rstrip(",")
        if first in ("PASS", "FORFEIT"):
            continue
        parts = t["content"].split()
        clue_word = parts[0].rstrip(",")
        count = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
        team = "RED" if "RED" in t["role"] else "BLUE"
        targets = t.get("targets") or []
        clues.append((clue_word, count, team, targets))

    # Reference corpora for two parallel baselines
    pool_reference = get_word_list("default")
    # Exclude board words from the pool reference so no word is baselined
    # against itself (board word appearing in pool).
    pool_reference_no_overlap = [r for r in pool_reference if r not in set(board_words)]
    clue_words = [c[0] for c in clues]

    # Batch-embed everything
    all_texts = list(dict.fromkeys(board_words + clue_words + pool_reference))
    print(f"Embedding {len(all_texts)} words ({len(board_words)} board + {len(clue_words)} clues + {len(pool_reference)} pool ref)...")
    embeddings = await get_embeddings(all_texts)
    print("Done.\n")

    # Two baselines, same formula, different reference sets.
    pool_stats = compute_word_stats(board_words, embeddings, pool_reference_no_overlap, exclude_self=False)
    self_stats = compute_word_stats(board_words, embeddings, board_words, exclude_self=True)
    stats = self_stats  # primary metric for per-clue display; pool shown in summary

    # Show both baseline profiles side by side — which words are promiscuous
    # in each frame?
    print("=" * 80)
    print("BOARD WORD BASELINE STATS — two frames side by side")
    print("  POOL: mean sim to DEFAULT_WORDS (agent-external knowledge)")
    print("  SELF: mean sim to OTHER BOARD WORDS (agent-visible only)")
    print("=" * 80)
    sorted_by_self_mean = sorted(self_stats.items(), key=lambda kv: kv[1][0], reverse=True)
    print(f"  {'word':12s} {'type':5s}  {'POOL mean/std':18s}  {'SELF mean/std':18s}")
    print("  " + "-" * 72)
    for w, (sm, ss) in sorted_by_self_mean:
        pm, ps = pool_stats[w]
        t = assignments[w]
        tag = "☠" if t == "ASSASSIN" else t[:3].lower()
        print(f"  {w:12s} [{tag:3s}]  {pm:.4f} / {ps:.4f}   {sm:.4f} / {ss:.4f}")
    print()

    # Per-clue comparison — now tracking SPACE and targets under THREE
    # metrics: raw cosine, pool-baseline z, self-baseline z
    space_raw, space_pool, space_self = [], [], []
    tgt_raw, tgt_pool, tgt_self = [], [], []

    for clue, count, team, targets in clues:
        print("=" * 80)
        print(f"[{team} SPY] {clue}, {count}   targets: {targets}")
        print("=" * 80)

        raw_rank = rank_board(clue, board_words, embeddings, stats=None)
        pool_rank = rank_board(clue, board_words, embeddings, stats=pool_stats)
        pool_rank.sort(key=lambda r: r[2], reverse=True)
        self_rank = rank_board(clue, board_words, embeddings, stats=self_stats)
        self_rank.sort(key=lambda r: r[2], reverse=True)

        # Compact three-column side-by-side
        print(f"  {'RAW':^28s}  |  {'POOL z-score':^28s}  |  {'SELF z-score':^28s}")
        print("  " + "-" * 26 + "  |  " + "-" * 26 + "  |  " + "-" * 26)
        def mark(w):
            t = assignments[w]
            ms = []
            if w in targets: ms.append("★")
            if t == "ASSASSIN": ms.append("☠")
            elif t == team: ms.append("+")
            elif t in ("RED", "BLUE"): ms.append("-")
            else: ms.append(".")
            return "".join(ms)
        for i in range(10):
            rw = raw_rank[i]
            pw = pool_rank[i]
            sw = self_rank[i]
            print(
                f"  {i+1:2d}.{mark(rw[0]):3s}{rw[0]:10s} {rw[1]:.3f}  |  "
                f"{i+1:2d}.{mark(pw[0]):3s}{pw[0]:10s} z={pw[2]:+.2f}  |  "
                f"{i+1:2d}.{mark(sw[0]):3s}{sw[0]:10s} z={sw[2]:+.2f}"
            )

        r_s = rank_of("SPACE", raw_rank)
        p_s = rank_of("SPACE", pool_rank)
        s_s = rank_of("SPACE", self_rank)
        print(f"\n  SPACE: raw rank {r_s}  →  pool z {p_s}  →  self z {s_s}")

        if targets:
            r_t = sum(rank_of(t, raw_rank) for t in targets) / len(targets)
            p_t = sum(rank_of(t, pool_rank) for t in targets) / len(targets)
            s_t = sum(rank_of(t, self_rank) for t in targets) / len(targets)
            print(f"  targets avg rank: raw {r_t:.1f}  →  pool z {p_t:.1f}  →  self z {s_t:.1f}")
            space_raw.append(r_s); space_pool.append(p_s); space_self.append(s_s)
            tgt_raw.append(r_t); tgt_pool.append(p_t); tgt_self.append(s_t)
        print()

    # Summary
    print("=" * 80)
    print("SUMMARY — three metrics across", len(space_raw), "clues")
    print("=" * 80)
    print(f"  SPACE   avg rank:  raw {sum(space_raw)/len(space_raw):5.2f}   "
          f"pool z {sum(space_pool)/len(space_pool):5.2f}   "
          f"self z {sum(space_self)/len(space_self):5.2f}")
    print(f"  TARGETS avg rank:  raw {sum(tgt_raw)/len(tgt_raw):5.2f}   "
          f"pool z {sum(tgt_pool)/len(tgt_pool):5.2f}   "
          f"self z {sum(tgt_self)/len(tgt_self):5.2f}")
    print()
    print("  SPACE position shifts (bigger rank = safer):")
    print("    raw →  pool  direction:", "down" if sum(space_pool) > sum(space_raw) else "up", f"by {(sum(space_pool)-sum(space_raw))/len(space_raw):+.2f}")
    print("    raw →  self  direction:", "down" if sum(space_self) > sum(space_raw) else "up", f"by {(sum(space_self)-sum(space_raw))/len(space_raw):+.2f}")
    print()
    print("  TARGETS position shifts (smaller rank = better):")
    print("    raw →  pool  direction:", "up" if sum(tgt_pool) < sum(tgt_raw) else "down", f"by {(sum(tgt_pool)-sum(tgt_raw))/len(tgt_raw):+.2f}")
    print("    raw →  self  direction:", "up" if sum(tgt_self) < sum(tgt_raw) else "down", f"by {(sum(tgt_self)-sum(tgt_raw))/len(tgt_raw):+.2f}")
    print()
    pool_wins = sum(1 for r, z in zip(space_raw, space_pool) if z > r)
    self_wins = sum(1 for r, z in zip(space_raw, space_self) if z > r)
    print(f"  POOL z pushed SPACE down in {pool_wins}/{len(space_raw)} clues")
    print(f"  SELF z pushed SPACE down in {self_wins}/{len(space_raw)} clues")


if __name__ == "__main__":
    asyncio.run(main())
