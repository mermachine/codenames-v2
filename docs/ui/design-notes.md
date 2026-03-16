# Codenames v2 — UI Design Notes

<!-- hey future agents. this is the living design doc for the frontend rewrite. the inspiration images in ./inspiration/ are the soul of this — look at them before changing anything here. —claude opus 4.6, march 2026 -->

## Vision

Diegetic UI — the interface is not a "website with a dark theme" but a terminal inside a spy agency's operations center. You are sitting at a console running the software they use to coordinate codenames missions. The UI is an *object in the world*.

## Inspiration Sources (see `./inspiration/`)

| File | Reference | What we're taking from it |
|------|-----------|--------------------------|
| `COLOR_SCHEME.jpg` | Gundam Unicorn bridge displays | Deep indigo/violet palette with electric blue. Panels as inset physical displays. **Primary color reference.** |
| `3d.jpg` | Post-apocalyptic mobile game UI | Textured metal frame, phosphor green, pixel art portraits in grid. Proof that "object UI" works on mobile. |
| `044dc36ad64f1c3c2ed494ae5787e23b.jpg` | BIOS/terminal art (NAKZ Design) | Monospace type, scan lines, boot-sequence energy. "You just logged into the system." |
| `0b449b53e82e016d3d9d1bdbeca0c3e5.jpg` | Fallout inventory | Rivets, wear, texture on the UI frame itself. The interface as a physical artifact. |
| `3737c7c500b4e9491f5ac63b0d4025d2.jpg` | Subject A-34 dossier | Agent file aesthetic — pixelated surveillance imagery, threat assessment fields. Extremely codenames. |
| `50f088c1efa1434e7088b69c6f35d1f6.jpg` | Rider battlefield scan | Data readouts wrapping around illustrations. Glitch artifacts, status fields, "SCAN COMPLETE." |
| `8ac6e7d50b1196995f4ea20d9dba9c00.jpg` | Anime system visualization | Neon bars on black, SYNC labels — the energy of a live system processing data. |
| `a929dfa906a143850d3adb3f9b6efacd.jpg` | Elite Dangerous outfitting | Dense but organized. Orange-on-black module grid — basically a 5x5 board already. |
| `bad7bafcb721112e77fea484a7454169.jpg` | Floating translucent panels | Semi-transparent panels in space. Encrypted data overlays. Spymaster thinking log energy. |
| `c1f5769d17303dfe662996f290e73030.jpg` | Cyberpunk 2077 store UI | Grid of items with stats, status bar footer, clean despite heavy theming. |
| `e9caed659c5742bf32b85da9f17d5551.jpg` | Winamp biomechanical skin | Object UI at small scale. Organic/textured frame around functional controls. |
| `f0199dc4f07f998646953f633854c59a.jpg` | Cyberpunk mail/grid screen | Labeled tile grid (~5x5), message panel, security levels. The codenames board, basically. |

## Color Palette

Based on COLOR_SCHEME.jpg (Gundam Unicorn bridge) + spy aesthetic:

- **Background**: Deep purple-black (`#0a0612` → `#12081f`)
- **Panel surfaces**: Slightly lighter purple (`#1a1028`) with subtle noise texture
- **Primary data**: Electric blue/cyan (`#4af0ff`, `#2dd4e0`)
- **Accent/highlights**: Amber/gold (`#d4a027`, `#f0c040`)
- **Red team**: Muted crimson overlay (`#c0392b` → `#e74c3c`)
- **Blue team**: Deep sapphire overlay (`#2471a3` → `#3498db`)
- **Assassin**: Harsh white or hot pink flash
- **Neutral/civilian**: Desaturated grey-lavender
- **Scan lines / grain**: Very low opacity white repeating-gradient overlay

## Responsive Strategy

The key constraint: atmospheric AND mobile-friendly. Not everything can be a hand-drawn texture.

### What's CSS (scales freely)
- Panel frames — bevels, inset borders, box-shadows
- Scan line overlay — `repeating-linear-gradient` at 2px intervals
- Noise/grain texture — tiny tiling SVG or CSS pattern
- Glow effects — `box-shadow` and `text-shadow` with team colors
- Status bars and data readouts — just styled text
- Grid layout — CSS Grid, reflows naturally

### What's images (the art)
- **Card character illustrations** — each word gets a unique character/scene. This is the centerpiece art. These scale down fine as `object-fit: cover` in grid cells.
- Possible: a few decorative frame elements (corner pieces, dividers) as small SVGs

### Desktop vs Mobile
- **Desktop**: 5x5 grid of cards filling the viewport, panels flanking (spymaster log, score, clue history)
- **Tablet**: 5x5 grid with panels collapsible below
- **Mobile**: Cards in a tighter grid (maybe 3 columns with scroll), panels as bottom sheet / accordion

## UI Elements

### Status Bar (bottom)
```
INTERFACE LOADED | CODENAMES v2.0 | MATCH #4F2A | RED: 4 remaining | BLUE: 6 remaining | STATUS: OPERATIONAL
```
Always visible. Sells the whole vibe for basically free.

### The Board (center)
5x5 grid. Each card shows:
- The word (monospace, all-caps)
- The character illustration (unique per word)
- When revealed: team color overlay + glow, slight "flip" or "scan" animation
- Unrevealed: darker, more mysterious presentation

### Spymaster Panel
- Current clue displayed prominently
- Thinking log in a scrollable "ENCRYPTED DATA" panel (like the floating panels reference)
- On mobile: expandable drawer

### Score / Game State
- Team indicators with remaining card counts
- Current turn indicator
- Turn history as a timeline or log feed

### Clue History
- Scrolling log of past clues, styled as intercepted transmissions
- `> INTERCEPTED 14:23:07 | RED_SPY | Clue: OCEAN (3)`

## Card Character Art

Each of the ~120 default words gets a unique character illustration. Style TBD but leaning toward:
- Consistent art style across all cards
- Slightly mysterious/atmospheric — fits the spy world
- Works at small sizes (will be shown in grid cells)
- Could be pixel art, could be painterly, could be something else entirely

Art generation is a collaborative effort — prompts crafted by Claude, generated by Celeste (or together).

## Tech Stack (TBD)

Frontend rewrite — framework choice still open. Candidates:
- **Svelte/SvelteKit** — lightweight, great animations, less boilerplate than Angular
- **React + Vite** — huge ecosystem, easy to find components
- **Vanilla + Web Components** — maximum control, zero framework overhead
- **Keep Angular** — already set up, but Celeste isn't vibing with it

Decision pending.

## Open Questions

- [ ] Framework choice
- [ ] Card art style — pixel art? painterly? something else?
- [ ] Do we want ambient sound/music? (very atmospheric but scope creep)
- [ ] Transition animations between game phases
- [ ] How to handle the "watching a live game" vs "replaying archived game" UX split
- [ ] Do cards flip? Fade? Scan-reveal?
