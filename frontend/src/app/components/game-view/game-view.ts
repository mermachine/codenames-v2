import { Component, OnInit } from '@angular/core';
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

  constructor(
    private route: ActivatedRoute,
    private gameService: GameService
  ) { }

  ngOnInit() {
    const id = this.route.snapshot.paramMap.get('id');
    console.log('GameView: Loading match', id);
    if (id) {
      this.gameService.getMatch(id).subscribe({
        next: (data) => {
          console.log('GameView: Received data', data);
          console.log('GameView: initial_state', data.initial_state);
          console.log('GameView: transcript length', data.transcript?.length);

          this.match = data;
          // Initialize
          try {
            this.initialState = GameLogic.getInitialState(data.initial_state);
            console.log('GameView: initialState created', this.initialState);
          } catch (e) {
            console.error('GameView: Error in getInitialState', e);
          }

          // Start automatically at the END of the game
          this.currentTurnIndex = data.transcript.length - 1;
          console.log('GameView: currentTurnIndex', this.currentTurnIndex);

          this.updateViewState();
          console.log('GameView: viewState after update', this.viewState);
          console.log('GameView: match && viewState =', !!(this.match && this.viewState));
        },
        error: (err) => {
          console.error('GameView: API Error', err);
        }
      });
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
