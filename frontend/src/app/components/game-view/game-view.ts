import { Component, OnInit, OnDestroy, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { GameService } from '../../services/game';
import { WebSocketService } from '../../services/websocket.service';
import { GameRecord, CodenamesState, Turn, CardType, ClueAnalysis, WsTurnMessage } from '../../models';
import { GameLogic } from '../../utils/game-logic';

@Component({
  selector: 'app-game-view',
  standalone: true,
  imports: [CommonModule, RouterLink],
  templateUrl: './game-view.html',
  styleUrl: './game-view.css',
})
export class GameView implements OnInit, OnDestroy {
  match: GameRecord | null = null;
  currentTurnIndex: number = -1;
  viewState: CodenamesState | null = null;
  initialState: CodenamesState | null = null;
  error: string | null = null;

  isLive = false;
  liveTranscript: Turn[] = [];
  showAllThinking = false;
  expandedThinking: Set<number> = new Set();

  private wsSub: Subscription | null = null;

  constructor(
    private route: ActivatedRoute,
    private gameService: GameService,
    private wsService: WebSocketService,
    private cdr: ChangeDetectorRef,
  ) {}

  ngOnInit() {
    const id = this.route.snapshot.paramMap.get('id');
    if (!id) {
      this.error = 'No match ID provided.';
      return;
    }

    this.gameService.getRunningMatches().subscribe({
      next: (running) => {
        const isRunning = running.some((m) => m.match_id === id);
        if (isRunning) {
          this.connectLive(id);
        } else {
          this.loadReplay(id);
        }
      },
      error: () => this.loadReplay(id),
    });
  }

  ngOnDestroy() {
    this.wsSub?.unsubscribe();
    this.wsService.disconnect();
  }

  private loadReplay(id: string) {
    this.isLive = false;
    this.gameService.getMatch(id).subscribe({
      next: (data) => {
        this.match = data;
        try {
          this.initialState = GameLogic.getInitialState(data.initial_state);
          this.currentTurnIndex = data.transcript.length - 1;
          this.updateViewState();
        } catch (e) {
          console.error('Error parsing game state:', e);
          this.error = 'Failed to parse game state.';
        }
        this.cdr.detectChanges();
      },
      error: () => {
        this.error = 'Match not found or failed to load.';
        this.cdr.detectChanges();
      },
    });
  }

  private connectLive(id: string) {
    this.isLive = true;
    this.liveTranscript = [];

    this.wsSub = this.wsService.connect(id).subscribe({
      next: (msg) => {
        if (msg.type === 'turn') {
          const turn = msg as WsTurnMessage;
          this.liveTranscript.push({
            role: turn.role,
            content: turn.content,
            thinking: turn.thinking,
          });

          if (this.viewState) {
            this.viewState = {
              ...this.viewState,
              revealed: turn.state.revealed,
              current_team: turn.state.current_team,
              phase: turn.state.current_phase,
              red_remaining: turn.state.red_remaining,
              blue_remaining: turn.state.blue_remaining,
              consecutive_passes: turn.state.consecutive_passes,
              words: turn.state.words,
            };
          } else {
            this.viewState = {
              words: turn.state.words,
              assignments: {},
              revealed: turn.state.revealed,
              current_team: turn.state.current_team,
              phase: turn.state.current_phase,
              current_clue: null,
              guesses_remaining: 0,
              starting_team: turn.state.current_team,
              consecutive_passes: turn.state.consecutive_passes,
              red_remaining: turn.state.red_remaining,
              blue_remaining: turn.state.blue_remaining,
            };
          }

          this.currentTurnIndex = this.liveTranscript.length - 1;
          this.cdr.detectChanges();
        } else if (msg.type === 'game_end') {
          this.isLive = false;
          this.loadReplay(msg.match_id);
        }
      },
      error: () => {
        this.error = 'Lost connection to live game.';
        this.cdr.detectChanges();
      },
    });
  }

  updateViewState() {
    if (!this.initialState || !this.match) return;
    this.viewState = GameLogic.calculateStateAtTurn(
      this.initialState,
      this.match.transcript,
      this.currentTurnIndex,
    );
  }

  prevTurn() {
    if (this.currentTurnIndex >= 0) {
      this.currentTurnIndex--;
      this.updateViewState();
      this.updateAnalysisForTurn();
    }
  }

  nextTurn() {
    if (this.match && this.currentTurnIndex < this.match.transcript.length - 1) {
      this.currentTurnIndex++;
      this.updateViewState();
      this.updateAnalysisForTurn();
    }
  }

  jumpToTurn(index: number) {
    this.currentTurnIndex = index;
    this.updateViewState();
    this.updateAnalysisForTurn();
  }

  get transcript(): Turn[] {
    return this.isLive ? this.liveTranscript : this.match?.transcript ?? [];
  }

  getAgentName(role: string): string {
    if (!this.match) return role;
    const name = this.match.agents[role];
    if (!name) return role;
    const parenMatch = name.match(/\((.+)\)/);
    return parenMatch ? parenMatch[1] : name;
  }

  isClue(turn: Turn): boolean {
    return turn.role.includes('SPY');
  }

  isNewRound(index: number): boolean {
    if (index === 0) return true;
    const turn = this.transcript[index];
    const prev = this.transcript[index - 1];
    // New round when a spymaster follows a guesser (team switch)
    return turn.role.includes('SPY') && prev.role.includes('GUESS');
  }

  getGuessResult(turn: Turn): CardType | 'PASS' | null {
    if (!turn.role.includes('GUESS')) return null;
    if (turn.content === 'PASS') return 'PASS';
    if (!this.match) return null;
    return this.match.initial_state.assignments[turn.content] || null;
  }

  toggleThinking(index: number) {
    if (this.expandedThinking.has(index)) {
      this.expandedThinking.delete(index);
    } else {
      this.expandedThinking.add(index);
    }
  }

  toggleAllThinking() {
    this.showAllThinking = !this.showAllThinking;
    if (this.showAllThinking) {
      this.transcript.forEach((t, i) => {
        if (t.thinking) this.expandedThinking.add(i);
      });
    } else {
      this.expandedThinking.clear();
    }
  }

  isThinkingVisible(index: number): boolean {
    return this.expandedThinking.has(index);
  }

  // --- Embedding analysis ---

  clueAnalysis: ClueAnalysis | null = null;
  analysisLoading = false;
  analysisError: string | null = null;
  showFullRanking = false;
  private analysisCache: Map<number, ClueAnalysis> = new Map();

  get currentTurnIsClue(): boolean {
    if (this.currentTurnIndex < 0) return false;
    const turn = this.transcript[this.currentTurnIndex];
    return turn?.role.includes('SPY') && !['PASS', 'FORFEIT'].includes(turn.content.split(' ')[0]);
  }

  // Called whenever the turn changes — auto-shows cached analysis
  private updateAnalysisForTurn() {
    this.showFullRanking = false;
    if (this.currentTurnIsClue && this.analysisCache.has(this.currentTurnIndex)) {
      this.clueAnalysis = this.analysisCache.get(this.currentTurnIndex)!;
      this.analysisError = null;
    } else {
      this.clueAnalysis = null;
      this.analysisError = null;
    }
  }

  analyzeCurrentTurn() {
    if (!this.match || this.currentTurnIndex < 0) return;

    // Already cached?
    if (this.analysisCache.has(this.currentTurnIndex)) {
      this.clueAnalysis = this.analysisCache.get(this.currentTurnIndex)!;
      return;
    }

    this.analysisLoading = true;
    this.analysisError = null;

    this.gameService.analyzeMatch(this.match.match_id, this.currentTurnIndex).subscribe({
      next: (result) => {
        const analysis = result.clues[0] || null;
        if (analysis) {
          this.analysisCache.set(this.currentTurnIndex, analysis);
        }
        this.clueAnalysis = analysis;
        this.analysisLoading = false;
        this.cdr.detectChanges();
      },
      error: () => {
        this.analysisError = 'Analysis failed';
        this.analysisLoading = false;
        this.cdr.detectChanges();
      },
    });
  }

  clearAnalysis() {
    this.clueAnalysis = null;
    this.analysisError = null;
  }

  // Summary helpers
  get guessedScores() {
    if (!this.clueAnalysis) return [];
    return this.clueAnalysis.board_ranking.filter((s) => s.was_guessed);
  }

  get topOwnCards() {
    if (!this.clueAnalysis) return [];
    return this.clueAnalysis.board_ranking
      .filter((s) => s.card_type === this.clueAnalysis!.team)
      .slice(0, 3);
  }

  get topDangers() {
    if (!this.clueAnalysis) return [];
    const opponent = this.clueAnalysis.team === 'RED' ? 'BLUE' : 'RED';
    return this.clueAnalysis.board_ranking
      .filter((s) => s.card_type === 'ASSASSIN' || s.card_type === opponent)
      .slice(0, 3);
  }

  getCardClass(word: string): string {
    if (!this.viewState) return '';
    const revealed = this.viewState.revealed[word];
    if (revealed) return `card revealed type-${revealed.toLowerCase()}`;
    return 'card hidden';
  }
}
