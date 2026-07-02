/* Codenames AI-vs-AI replay viewer.
   Vanilla JS, no build step. Data is static JSON exported from the archive
   by backend/export_archives.py. Routing is hash-based:
     #/                 game list
     #/g/<match_id>     game at step 0
     #/g/<match_id>/<k> game at step k  (step k = "after transcript entry k-1")
*/

"use strict";

/* Editorial deep link: the clearest embedding-overlay moment in the archive.
   e480bd2b turn 18: RED (claude-sonnet-4) clues MOVEMENT,3 with the assassin
   sitting at embedding rank 2 — the guesser (gpt-5.4-mini) threads past it.
   Step 19 = the moment the clue is given; step through to watch the guesses. */
const ANALYSIS_SPOTLIGHT = {
  matchId: "e480bd2b-6af8-453a-bd24-4a859db7dcb1",
  step: 19,
};

/* ---------------------------------------------------------------- *
 *  Pure replay logic (no DOM — also exercised by the node sanity test)
 * ---------------------------------------------------------------- */

function parseClue(content) {
  const m = /^(.+?),\s*(\d+)\s*$/.exec((content || "").trim());
  if (!m) return null;
  return { clue: m[1].trim().toUpperCase(), count: parseInt(m[2], 10) };
}

function roleTeam(role) {
  return role.startsWith("RED") ? "RED" : "BLUE";
}

/** Outcome of transcript entry i, given the record. */
function entryOutcome(record, i) {
  const entry = record.transcript[i];
  const team = roleTeam(entry.role);
  if (entry.role.endsWith("_SPY")) {
    const clue = parseClue(entry.content);
    return { kind: "clue", team, clue, raw: entry.content };
  }
  const word = (entry.content || "").trim().toUpperCase();
  if (word === "PASS") return { kind: "pass", team };
  const assignments = record.initial_state.assignments || {};
  if (!(word in assignments)) return { kind: "offboard", team, word };
  const cardType = assignments[word];
  return { kind: "guess", team, word, cardType, own: cardType === team };
}

/** Replay the transcript up to (not including) step k. Step 0 = fresh board. */
function replayAt(record, k) {
  const transcript = record.transcript || [];
  const n = Math.max(0, Math.min(k, transcript.length));
  const revealed = {}; // word -> { cardType, ordinal, entryIndex }
  let activeClue = null;
  let guessesLeft = 0;
  let ordinal = 0;
  let lastReveal = null;

  for (let i = 0; i < n; i++) {
    const out = entryOutcome(record, i);
    if (out.kind === "clue") {
      activeClue = { team: out.team, clue: out.clue, turnIndex: i, raw: out.raw };
      guessesLeft = out.clue ? out.clue.count + 1 : 1;
    } else if (out.kind === "pass" || out.kind === "offboard") {
      activeClue = null;
    } else if (out.kind === "guess") {
      if (!(out.word in revealed)) {
        ordinal += 1;
        revealed[out.word] = { cardType: out.cardType, ordinal, entryIndex: i };
      }
      lastReveal = out.word;
      if (out.own) {
        guessesLeft -= 1;
        if (guessesLeft <= 0) activeClue = null;
      } else {
        activeClue = null;
      }
    }
  }

  const assignments = record.initial_state.assignments || {};
  const left = { RED: 0, BLUE: 0 };
  for (const [word, ct] of Object.entries(assignments)) {
    if ((ct === "RED" || ct === "BLUE") && !(word in revealed)) left[ct] += 1;
  }

  return {
    step: n,
    total: transcript.length,
    revealed,
    activeClue,
    lastReveal,
    left,
    lastEntryIndex: n - 1,
    atEnd: n === transcript.length,
  };
}

/* ---------------------------------------------------------------- *
 *  Small helpers
 * ---------------------------------------------------------------- */

function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  if (attrs) {
    for (const [key, val] of Object.entries(attrs)) {
      if (val == null) continue;
      if (key === "class") node.className = val;
      else if (key === "text") node.textContent = val;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), val);
      else node.setAttribute(key, val);
    }
  }
  for (const child of children.flat()) {
    if (child == null) continue;
    node.append(child.nodeType ? child : document.createTextNode(child));
  }
  return node;
}

function agentShort(name) {
  const m = /\(([^)]+)\)\s*$/.exec(name || "");
  return m ? m[1] : (name || "?");
}

function teamLabel(agents, team) {
  const names = [agentShort(agents[team + "_SPY"]), agentShort(agents[team + "_GUESS"])];
  const uniq = [...new Set(names)];
  // Early archive entries name agents after their role ("RED_SPY", "RedSpy").
  // That is noise, not identity — collapse it.
  if (uniq.every((n) => /^(red|blue)[\s_]?(spy|guess)$/i.test(n))) return "unnamed agents";
  return uniq.join(" + ");
}

function fmtDate(iso) {
  if (!iso) return "";
  return iso.slice(0, 10);
}

function typeDotClass(cardType) {
  return {
    RED: "dot dot-red",
    BLUE: "dot dot-blue",
    NEUTRAL: "dot dot-neutral",
    ASSASSIN: "dot dot-assassin",
  }[cardType] || "dot";
}

const SKULL = "☠";      // ☠
const TARGET_MARK = "◎"; // ◎
const GUESS_MARK = "▸";  // ▸

/* ---------------------------------------------------------------- *
 *  App state + routing
 * ---------------------------------------------------------------- */

const state = {
  index: null,
  games: new Map(),   // match_id -> record
  showKey: true,
  showAllSim: false,
  autoplay: null,     // interval id
};

async function fetchJSON(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText} for ${path}`);
  return res.json();
}

function appRoot() {
  return document.getElementById("app");
}

function showError(err) {
  const root = appRoot();
  root.replaceChildren(
    el("p", { class: "error-note" },
      "Could not load replay data (", String(err.message || err), "). ",
      "If you opened this file directly, serve it instead: ",
      el("code", { text: "python3 -m http.server -d site" })),
  );
}

function stopAutoplay() {
  if (state.autoplay) {
    clearInterval(state.autoplay);
    state.autoplay = null;
  }
}

function parseRoute() {
  const hash = location.hash || "#/";
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts[0] === "g" && parts[1]) {
    const step = parts[2] != null ? parseInt(parts[2], 10) : 0;
    return { view: "game", matchId: parts[1], step: Number.isNaN(step) ? 0 : step };
  }
  return { view: "home" };
}

async function route() {
  stopAutoplay();
  const r = parseRoute();
  try {
    if (!state.index) state.index = await fetchJSON("data/index.json");
    if (r.view === "home") {
      renderHome();
    } else {
      if (!state.games.has(r.matchId)) {
        state.games.set(r.matchId, await fetchJSON(`data/games/${r.matchId}.json`));
      }
      state.showAllSim = false;
      renderGame(state.games.get(r.matchId), r.step);
    }
  } catch (err) {
    showError(err);
  }
}

function setStep(record, k) {
  const total = record.transcript.length;
  const step = Math.max(0, Math.min(k, total));
  history.replaceState(null, "", `#/g/${record.match_id}/${step}`);
  renderGame(record, step);
}

/* ---------------------------------------------------------------- *
 *  Home view
 * ---------------------------------------------------------------- */

function gameRowNode(g) {
  const winnerChip = g.winner
    ? el("span", { class: "chip" },
        el("i", { class: typeDotClass(g.winner) }), `${g.winner} wins`)
    : el("span", { class: "chip", text: "interrupted" });

  const badges = [];
  if (g.analyses_turns && g.analyses_turns.length) {
    badges.push(el("span", { class: "chip", text: `embedding analysis ×${g.analyses_turns.length}` }));
  }
  if (g.has_thinking) badges.push(el("span", { class: "chip", text: "spymaster thinking" }));

  return el("li", null,
    el("a", { class: "game-row", href: `#/g/${g.match_id}` },
      el("div", { class: "row-top" },
        el("span", { class: "matchup" },
          el("span", { class: "team-red", text: teamLabel(g.agents, "RED") }),
          " vs ",
          el("span", { class: "team-blue", text: teamLabel(g.agents, "BLUE") })),
        winnerChip),
      el("div", { class: "row-meta" },
        el("span", { text: fmtDate(g.timestamp) }),
        el("span", { text: `${g.clues} clue rounds · ${g.turns} turns` }),
        badges)));
}

function renderHome() {
  document.title = "Codenames: AI vs AI — Replay Archive";
  const idx = state.index;
  const root = appRoot();
  const games = idx.games || [];
  const featured = games.find((g) => g.match_id === idx.featured);
  const spotlightGame = games.find((g) => g.match_id === ANALYSIS_SPOTLIGHT.matchId);

  const hero = el("section", { class: "hero" },
    el("h1", { text: "Watch AI agents play Codenames" }),
    el("p", { class: "sub" },
      "Four LLM agents per match — two spymasters, two guessers — replayed ",
      "turn by turn from the game archive: every clue, every guess, the spymaster's ",
      "reasoning, and (where it exists) an embedding analysis of what the clue was ",
      "“near” versus what the guesser actually did."));

  if (featured) {
    hero.append(
      el("a", { class: "feature-card", href: `#/g/${featured.match_id}` },
        el("p", { class: "feature-kicker", text: "Start here" }),
        el("p", { class: "feature-title" },
          el("span", { class: "team-red", text: teamLabel(featured.agents, "RED") }),
          " vs ",
          el("span", { class: "team-blue", text: teamLabel(featured.agents, "BLUE") })),
        el("p", { class: "feature-desc" },
          "A complete cross-model match with clean, legible clue-craft on both sides ",
          "— and an ending worth stepping to: one team clues its own guesser ",
          "straight into the assassin.")));
  }
  if (spotlightGame) {
    hero.append(
      el("p", { class: "feature-alt" },
        "Or jump straight to the ",
        el("a", { href: `#/g/${ANALYSIS_SPOTLIGHT.matchId}/${ANALYSIS_SPOTLIGHT.step}` },
          "embedding-analysis overlay in action"),
        " — a clue given with the assassin as the 2nd-nearest word on the board."));
  }

  const label = el("p", { class: "list-section-label", text: `All archived games (${games.length})` });
  const list = el("ul", { class: "game-list" }, games.map(gameRowNode));

  root.replaceChildren(hero, label, list);
}

/* ---------------------------------------------------------------- *
 *  Game view
 * ---------------------------------------------------------------- */

function verdictText(out) {
  if (out.kind === "pass") return "passes";
  if (out.kind === "offboard") return "not on board";
  if (out.cardType === "ASSASSIN") return `${SKULL} ASSASSIN`;
  if (out.own) return `✓ ${out.cardType}`;
  return `✗ ${out.cardType} — turn over`;
}

function boardNode(record, replay) {
  const { words, assignments } = record.initial_state;
  const board = el("div", { class: "board", role: "grid", "aria-label": "game board" });
  for (const word of words) {
    const rev = replay.revealed[word];
    const ct = assignments[word];
    const card = el("div", {
      class: "card" + (rev ? ` revealed ${rev.cardType}` : "") + (replay.lastReveal === word ? " latest" : ""),
      role: "gridcell",
      title: rev ? `${word} — ${rev.cardType}, reveal #${rev.ordinal}` : word,
    });
    if (rev) {
      card.append(el("span", { class: "order-chip", text: String(rev.ordinal) }));
    } else if (state.showKey) {
      card.append(ct === "ASSASSIN"
        ? el("span", { class: "key-dot assassin-glyph", text: SKULL, "aria-label": "assassin" })
        : el("span", { class: `key-dot ${typeDotClass(ct)}`, "aria-label": ct }));
    }
    const w = el("span", { class: "word", text: word });
    card.append(w);
    if (rev && rev.cardType === "ASSASSIN") card.append(el("span", { class: "skull", text: SKULL }));
    board.append(card);
  }
  return board;
}

function statusNode(record, replay) {
  const bar = el("div", { class: "status-bar" });
  if (replay.activeClue) {
    const c = replay.activeClue;
    bar.append(
      el("div", { class: `clue-banner ${c.team.toLowerCase()}` },
        el("span", { class: `clue-team team-${c.team.toLowerCase()}`, text: c.team }),
        el("span", { class: "clue-word", text: c.clue ? c.clue.clue : c.raw }),
        c.clue ? el("span", { class: "clue-count", text: `· ${c.clue.count}` }) : null));
  }
  bar.append(
    el("span", { class: "score-line" },
      el("span", null, el("b", { class: "team-red", text: String(replay.left.RED) }), " red left"),
      el("span", null, el("b", { class: "team-blue", text: String(replay.left.BLUE) }), " blue left")));

  if (replay.atEnd) {
    const winner = (record.result || {}).winner;
    bar.append(winner
      ? el("span", { class: "winner-banner" },
          el("span", { class: `team-${winner.toLowerCase()}`, text: winner }), " wins")
      : el("span", { class: "winner-banner", text: "game interrupted — no winner" }));
  }
  return bar;
}

function nowPanel(record, replay) {
  const panel = el("section", { class: "panel" }, el("h2", { text: "Now" }));
  if (replay.lastEntryIndex < 0) {
    panel.append(el("p", { class: "now-line", text: "Board dealt. Step forward to begin." }));
    return panel;
  }
  const out = entryOutcome(record, replay.lastEntryIndex);
  const teamSpan = el("span", { class: `team-${out.team.toLowerCase()}`, text: out.team });
  const line = el("p", { class: "now-line" });
  if (out.kind === "clue") {
    line.append(teamSpan, " spymaster clues ",
      el("b", { text: out.clue ? `${out.clue.clue} · ${out.clue.count}` : out.raw }));
  } else if (out.kind === "pass") {
    line.append(teamSpan, " guesser ", el("b", { text: "passes" }));
  } else if (out.kind === "offboard") {
    line.append(teamSpan, " guesses ", el("b", { text: out.word }),
      " ", el("span", { class: "verdict", text: "— not a board word" }));
  } else {
    line.append(teamSpan, " guesses ", el("b", { text: out.word }),
      " ", el("span", { class: "verdict", text: "— " + verdictText(out) }));
  }
  panel.append(line);
  return panel;
}

function thinkingPanel(record, replay) {
  const clue = replay.activeClue;
  if (!clue) return null;
  const entry = record.transcript[clue.turnIndex];
  const thinking = (entry.thinking || "").trim();
  if (!thinking || thinking === "...") return null;
  return el("section", { class: "panel" },
    el("h2", { text: "Spymaster thinking" }),
    el("p", { class: "thinking-clue-ref", text: `${clue.team} — for clue “${entry.content}”` }),
    el("p", { class: "thinking-body", text: thinking }));
}

function analysisPanel(record, replay) {
  const clue = replay.activeClue;
  if (!clue) return null;
  const analysis = (record.analyses || {})[String(clue.turnIndex)];
  if (!analysis) return null;

  const ranking = analysis.board_ranking || [];
  const maxSim = Math.max(...ranking.map((r) => Math.max(r.similarity, 0)), 0.0001);

  // Words already off the board when this clue was given (dim their rows).
  const preRevealed = new Set(
    Object.entries(replay.revealed)
      .filter(([, r]) => r.entryIndex < clue.turnIndex)
      .map(([w]) => w));

  const panel = el("section", { class: "panel" }, el("h2", { text: "Embedding analysis" }));

  panel.append(el("p", { class: "analysis-note" },
    `Cosine similarity of each board word to “${analysis.clue}” `,
    `(${analysis.embedding_model || "embedding model"}). `,
    "The gap between this ranking and what the guesser does is the point."));

  const chips = el("div", { class: "analysis-summary" });
  if (analysis.targets && analysis.targets.length) {
    chips.append(el("span", { class: "chip", text: `targets: ${analysis.targets.join(", ")}` }));
    if (analysis.target_avg_rank != null) {
      chips.append(el("span", { class: "chip", text: `target avg rank ${analysis.target_avg_rank}` }));
    }
  }
  if (analysis.assassin_rank != null) {
    chips.append(el("span", { class: "chip" },
      el("i", { class: "dot dot-assassin" }), `assassin rank ${analysis.assassin_rank}`));
  }
  if (chips.childNodes.length) panel.append(chips);

  panel.append(el("div", { class: "sim-legend" },
    el("span", { class: "chip" }, el("i", { class: "dot dot-red" }), "red"),
    el("span", { class: "chip" }, el("i", { class: "dot dot-blue" }), "blue"),
    el("span", { class: "chip" }, el("i", { class: "dot dot-neutral" }), "neutral"),
    el("span", { class: "chip" }, el("i", { class: "dot dot-assassin" }), `${SKULL} assassin`),
    el("span", { class: "chip", text: `${TARGET_MARK} spymaster target` }),
    el("span", { class: "chip", text: `${GUESS_MARK} actually guessed` }),
    el("span", { class: "chip", text: "† revealed earlier" })));

  const cutoff = 10;
  const visible = state.showAllSim
    ? ranking
    : ranking.filter((r, i) =>
        i < cutoff || r.is_target || r.was_guessed || r.card_type === "ASSASSIN");

  const rows = el("div", { class: "sim-rows" });
  let prevRank = 0;
  for (const r of visible) {
    if (r.rank > prevRank + 1) rows.append(el("div", { class: "sim-ellipsis", text: "⋯" }));
    prevRank = r.rank;
    const width = Math.max(2, Math.round((Math.max(r.similarity, 0) / maxSim) * 100));
    const dead = preRevealed.has(r.word);
    const row = el("div", {
      class: "sim-row" + (r.was_guessed ? " guessed" : ""),
      style: dead ? "opacity:.45" : null,
      title: `${r.word}: similarity ${r.similarity.toFixed(3)}, rank ${r.rank}, ${r.card_type}` +
        (r.is_target ? ", spymaster target" : "") +
        (r.was_guessed ? ", guessed this turn" : "") +
        (dead ? ", already revealed before this clue" : ""),
    },
      el("span", { class: "sim-rank", text: String(r.rank) }),
      el("span", { class: "sim-word" },
        el("i", { class: typeDotClass(r.card_type) }),
        el("span", { text: r.word + (dead ? " †" : "") }),
        r.card_type === "ASSASSIN" ? el("span", { class: "mark", text: SKULL }) : null,
        r.is_target ? el("span", { class: "mark", text: TARGET_MARK }) : null,
        r.was_guessed ? el("span", { class: "mark", text: GUESS_MARK }) : null),
      el("span", { class: "sim-bar-track" },
        el("span", { class: "sim-bar-wrap" },
          el("span", { class: `sim-bar ${r.card_type}`, style: `width:${width}%` })),
        el("span", { class: "sim-val", text: r.similarity.toFixed(2) })));
    rows.append(row);
  }
  panel.append(rows);

  if (ranking.length > visible.length || state.showAllSim) {
    panel.append(el("button", {
      class: "sim-more",
      text: state.showAllSim ? "show top only" : `show all ${ranking.length} words`,
      onclick: () => {
        state.showAllSim = !state.showAllSim;
        renderGame(record, replay.step);
      },
    }));
  }

  // The gap, in one line: embedding's top picks vs what was actually guessed.
  const rankOf = new Map(ranking.map((r) => [r.word, r.rank]));
  const live = ranking.filter((r) => !preRevealed.has(r.word));
  const topPicks = live.slice(0, 3).map((r) => r.word);
  const gap = el("p", { class: "gap-line" },
    "Embedding’s nearest: ", el("b", { text: topPicks.join(", ") }), ". ");
  if (analysis.guesses && analysis.guesses.length) {
    gap.append("Guesser played: ",
      el("b", { text: analysis.guesses.map((g) => `${g} (#${rankOf.get(g) ?? "?"})`).join(", ") }), ".");
  } else {
    gap.append("No guesses followed this clue.");
  }
  panel.append(gap);

  return panel;
}

function railNode(record, replay) {
  const rail = el("section", { class: "panel rail" }, el("h2", { text: "Transcript" }));
  const list = el("ul", { class: "rail-list" });

  const dealt = el("li", {
    class: "rail-item" + (replay.step === 0 ? " current" : ""),
  }, el("button", { onclick: () => setStep(record, 0), text: "— board dealt —" }));
  list.append(dealt);

  record.transcript.forEach((entry, i) => {
    const out = entryOutcome(record, i);
    const step = i + 1;
    const isClue = out.kind === "clue";
    const item = el("li", {
      class: "rail-item" +
        (isClue ? " clue-row" : "") +
        (replay.step === step ? " current" : "") +
        (step > replay.step ? " future" : ""),
    });
    const btn = el("button", { onclick: () => setStep(record, step) });
    btn.append(el("span", { class: `team-${out.team.toLowerCase()}`, text: out.team === "RED" ? "R" : "B" }));
    if (isClue) {
      btn.append(el("span", { text: out.clue ? `${out.clue.clue} · ${out.clue.count}` : out.raw }));
      if ((record.analyses || {})[String(i)]) {
        btn.append(el("span", { class: "has-analysis", text: "[analysis]" }));
      }
    } else if (out.kind === "pass") {
      btn.append(el("span", { text: "pass" }));
    } else {
      btn.append(el("span", { text: out.word }));
      btn.append(el("span", { class: "verdict", text: verdictText(out) }));
    }
    item.append(btn);
    list.append(item);
  });

  rail.append(list);
  return rail;
}

function toolbarNode(record, replay) {
  const total = replay.total;
  const bar = el("div", { class: "board-tools" });
  const btn = (label, title, onclick, disabled) =>
    el("button", { class: "step-btn", title, onclick, disabled: disabled ? "" : null, "aria-label": title, text: label });

  bar.append(
    btn("⏮", "First step", () => setStep(record, 0), replay.step === 0),
    btn("◀", "Previous step", () => setStep(record, replay.step - 1), replay.step === 0),
    btn("▶", "Next step", () => setStep(record, replay.step + 1), replay.atEnd),
    btn("⏭", "Final position", () => setStep(record, total), replay.atEnd));

  const play = el("button", {
    class: "step-btn",
    title: "Autoplay",
    "aria-pressed": state.autoplay ? "true" : "false",
    text: state.autoplay ? "⏸ pause" : "▶ play",
    onclick: () => {
      if (state.autoplay) {
        stopAutoplay();
        renderGame(record, replay.step);
        return;
      }
      state.autoplay = setInterval(() => {
        const cur = parseRoute();
        if (cur.view !== "game" || cur.step >= total) { stopAutoplay(); route(); return; }
        setStep(record, cur.step + 1);
      }, 1400);
      renderGame(record, replay.step);
    },
  });
  bar.append(play);

  bar.append(el("span", { class: "step-count", text: `step ${replay.step} / ${total}` }));

  const keyToggle = el("label", { class: "key-toggle" },
    el("input", {
      type: "checkbox",
      onchange: (e) => { state.showKey = e.target.checked; renderGame(record, replay.step); },
    }),
    "show key");
  keyToggle.querySelector("input").checked = state.showKey;
  bar.append(keyToggle);

  bar.append(el("span", { class: "kbd-hint" },
    el("kbd", { text: "←" }), " ", el("kbd", { text: "→" }), " step through the game"));
  return bar;
}

function renderGame(record, step) {
  const replay = replayAt(record, step);
  const agents = record.agents || {};
  document.title = `${teamLabel(agents, "RED")} vs ${teamLabel(agents, "BLUE")} — Codenames replay`;

  const head = el("div", { class: "game-head" },
    el("a", { class: "back", href: "#/", text: "← all games" }),
    el("h1", null,
      el("span", { class: "team-red", text: teamLabel(agents, "RED") }),
      " vs ",
      el("span", { class: "team-blue", text: teamLabel(agents, "BLUE") })),
    el("span", { class: "when", text: fmtDate(record.timestamp) }));

  const boardCol = el("div", { class: "board-col" },
    statusNode(record, replay),
    boardNode(record, replay),
    toolbarNode(record, replay));

  const sideCol = el("div", { class: "side-col" },
    nowPanel(record, replay),
    analysisPanel(record, replay),
    thinkingPanel(record, replay),
    railNode(record, replay));

  appRoot().replaceChildren(head, el("div", { class: "game-layout" }, boardCol, sideCol));

  // Keep the current transcript entry visible inside the rail *without*
  // scrolling the document (scrollIntoView would scroll every ancestor).
  const railList = document.querySelector(".rail-list");
  const current = document.querySelector(".rail-item.current");
  if (railList && current) {
    const top = current.offsetTop - railList.offsetTop;
    if (top < railList.scrollTop || top + current.offsetHeight > railList.scrollTop + railList.clientHeight) {
      railList.scrollTop = top - railList.clientHeight / 2;
    }
  }
}

/* ---------------------------------------------------------------- *
 *  Boot
 * ---------------------------------------------------------------- */

function onKey(e) {
  if (e.target && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
  const r = parseRoute();
  if (r.view !== "game") return;
  const record = state.games.get(r.matchId);
  if (!record) return;
  if (e.key === "ArrowRight") { e.preventDefault(); stopAutoplay(); setStep(record, r.step + 1); }
  else if (e.key === "ArrowLeft") { e.preventDefault(); stopAutoplay(); setStep(record, r.step - 1); }
  else if (e.key === "Home") { e.preventDefault(); stopAutoplay(); setStep(record, 0); }
  else if (e.key === "End") { e.preventDefault(); stopAutoplay(); setStep(record, record.transcript.length); }
}

function boot() {
  window.addEventListener("hashchange", route);
  window.addEventListener("keydown", onKey);
  route();
}

if (typeof document !== "undefined") {
  boot();
}

/* Exercised by the node sanity check (no DOM there). */
if (typeof module !== "undefined" && module.exports) {
  module.exports = { parseClue, entryOutcome, replayAt };
}
