import { Component, EventEmitter, Input, Output } from '@angular/core';
import { GameSummary } from '../../../models';

@Component({
  selector: 'app-match-list',
  standalone: true,
  templateUrl: './match-list.html',
  styleUrl: './match-list.css',
})
export class MatchList {
  @Input() matches: GameSummary[] = [];
  @Input() hasMore = false;
  @Output() matchSelected = new EventEmitter<string>();
  @Output() loadMore = new EventEmitter<void>();

  formatDate(timestamp: string): string {
    return new Date(timestamp).toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  }
}
