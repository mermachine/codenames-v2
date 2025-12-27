import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router } from '@angular/router';
import { GameService } from '../../services/game';
import { GameSummary } from '../../models';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './dashboard.html',
  styleUrl: './dashboard.css',
})
export class Dashboard implements OnInit {
  recentMatches: GameSummary[] = [];

  constructor(
    private gameService: GameService,
    private router: Router
  ) { }

  ngOnInit() {
    this.gameService.listMatches().subscribe(matches => {
      // Take last 6 matches
      this.recentMatches = matches.slice(0, 6);
    });
  }

  viewMatch(id: string) {
    this.router.navigate(['/match', id]);
  }

  formatDuration(startStr: string, endStr?: string): string {
    // Placeholder for duration formatting logic
    return "00m 00s";
  }

  getWinnerClass(winner: string | null): string {
    if (winner === 'RED') return 'red-win';
    if (winner === 'BLUE') return 'blue-win';
    return '';
  }
}
