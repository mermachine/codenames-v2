import { Component, OnInit, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { GameService } from '../../services/game';
import { GameRecord, CodenamesState } from '../../models';
import { GameLogic } from '../../utils/game-logic';

@Component({
  selector: 'app-game-view',
  standalone: true,
  imports: [CommonModule, RouterLink],
  templateUrl: './game-view.html',
  styleUrl: './game-view.css',
})
export class GameView implements OnInit {
  match: GameRecord | null = null;
  currentTurnIndex: number = -1; // -1 = Start of game (no turns parsed)
  viewState: CodenamesState | null = null;
  initialState: CodenamesState | null = null;

  error: string | null = null;

  constructor(
    private route: ActivatedRoute,
    private gameService: GameService,
    private cdr: ChangeDetectorRef
  ) { }

  ngOnInit() {
    const id = this.route.snapshot.paramMap.get('id');
    if (id) {
      this.gameService.getMatch(id).subscribe({
        next: (data) => {
          this.match = data;
          try {
            this.initialState = GameLogic.getInitialState(data.initial_state);

            // Start automatically at the END of the game
            this.currentTurnIndex = data.transcript.length - 1;
            this.updateViewState();
          } catch (e) {
            console.error('Error parsing game state:', e);
            this.error = 'Failed to parse game state.';
          }
          this.cdr.detectChanges();
        },
        error: (err) => {
          console.error('Failed to load match:', err);
          this.error = 'Match not found or failed to load.';
          this.cdr.detectChanges();
        }
      });
    } else {
      this.error = 'No match ID provided.';
    }
  }

  updateViewState() {
    if (!this.initialState || !this.match) return;
    this.viewState = GameLogic.calculateStateAtTurn(
      this.initialState,
      this.match.transcript,
      this.currentTurnIndex
    );
  }

  // Navigation Controls
  prevTurn() {
    if (this.currentTurnIndex >= -1) {
      this.currentTurnIndex--;
      this.updateViewState();
    }
  }

  nextTurn() {
    if (this.match && this.currentTurnIndex < this.match.transcript.length - 1) {
      this.currentTurnIndex++;
      this.updateViewState();
    }
  }

  jumpToTurn(index: number) {
    this.currentTurnIndex = index;
    this.updateViewState();
  }

  // Helpers for Template
  getCardClass(word: string): string {
    if (!this.viewState) return '';

    const type = this.viewState.assignments[word];
    const isRevealed = this.viewState.revealed[word];

    let classes = `card-type-${type.toLowerCase()} `;
    if (isRevealed) classes += 'revealed ';
    else classes += 'hidden ';

    return classes;
  }
}
