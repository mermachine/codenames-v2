# Roadmap

<!-- seeds planted here grow into pull requests elsewhere -->

Ideas and planned features for Codenames v2. Some are close, some are far. All are fair game for anyone with context and curiosity.

---

## Recently Completed

- **Structured Output** — Tool calling replaces regex parsing. Forced tool use for Anthropic and OpenAI/OpenRouter. Thinking logs preserved.
- **Transcript Windowing** — Sliding window with heuristic summary. Configurable per-agent, on by default (20 turns).
- **Turn Timeout** — 60s default, configurable. Prevents zombie games from hung API calls.
- **Explicit Provider Dispatch** — No more URL sniffing. `provider` field routes to correct API format.
- **SQLite Archive** — Replaced JSONL+JSON with SQLite. Indexed queries, async-safe. Auto-migrates legacy archives.
- **Anti-Cheat System** — Three-mode clue validation (strict/monitor/off). Morphological stem checking. Violations logged in game records.

---

## Gameplay Extensions

### Tournament Mode
Swiss-system tournaments with ELO ratings. Run a bracket of model matchups, track performance over time, surface which architectures dominate at which roles.

### Human-AI Hybrid
Mixed teams — human spymaster with AI guesser, or vice versa. The web frontend already has the bones for this; needs input handling and turn-wait logic.

### Variant Games
- **Spicy Codenames** — modified rules (e.g., multi-word clues, timed turns)
- **Codenames Pictures** — multimodal board using image descriptions
- **Duet Mode** — cooperative variant where both teams share partial information

---

## Analysis & Intelligence

### Adversarial Analysis
Detect spymaster clue leaks — cases where clue construction inadvertently reveals information about non-target cards. Flag suspicious patterns across games. The anti-cheat monitor mode is a first step; deeper analysis could cross-reference clue vectors with board topology.

### Cross-Model Analysis
Compare coordination strategies across architectures. Which models make better spymasters vs guessers? Do certain model pairs synergize? SQLite archive now makes querying across games feasible.

### Meta-Learning
Train agents on archived games. Use match history to identify successful clue patterns and improve prompt construction.

### RL Training
Use match results to fine-tune agent prompts. Reward signals from win/loss, cards correctly identified, stalemate avoidance.

---

## UI / UX

### Spymaster Key Overlay
Toggle to reveal the secret card assignments on the live board. Useful for spectating and debugging.

### Match Replay Controls
Step through archived games with playback speed controls — pause, rewind, frame-by-frame. Turn the archive browser into a proper replay viewer.

### Dashboard Improvements
- Game statistics and win rates
- Model performance leaderboards
- Filter/sort archived games by model, outcome, duration
- Anti-cheat violation reports across games

---

## Infrastructure

### Concurrent Games
The async architecture supports it — run multiple matches simultaneously with independent WebSocket streams.

### Persistent Ratings
Store ELO or TrueSkill ratings across sessions. Track model performance longitudinally. SQLite is already in place for storage.

### Plugin System
Make it easy to add new game types beyond Codenames — the `Game` protocol is already generic.
