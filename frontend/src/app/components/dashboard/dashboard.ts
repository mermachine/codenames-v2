import { Component, OnInit, OnDestroy, ChangeDetectorRef } from '@angular/core';
import { Router } from '@angular/router';
import { GameService } from '../../services/game';
import { GameSummary, MatchConfig, MatchStatus } from '../../models';
import { StartMatchModal } from './start-match-modal/start-match-modal';
import { RunningMatches } from './running-matches/running-matches';
import { MatchList } from './match-list/match-list';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [StartMatchModal, RunningMatches, MatchList],
  templateUrl: './dashboard.html',
  styleUrl: './dashboard.css',
})
export class Dashboard implements OnInit, OnDestroy {
  matches: GameSummary[] = [];
  runningMatches: MatchStatus[] = [];
  showStartModal = false;
  limit = 20;
  hasMore = false;

  private pollingId: ReturnType<typeof setInterval> | null = null;

  constructor(
    private gameService: GameService,
    private router: Router,
    private cdr: ChangeDetectorRef,
  ) {}

  ngOnInit() {
    this.loadMatches();
    this.loadRunning();
    this.pollingId = setInterval(() => this.loadRunning(), 10_000);
  }

  ngOnDestroy() {
    if (this.pollingId) {
      clearInterval(this.pollingId);
    }
  }

  loadMatches() {
    this.gameService.listMatches(this.limit).subscribe((matches) => {
      this.hasMore = matches.length >= this.limit;
      this.matches = matches;
      this.cdr.detectChanges();
    });
  }

  loadMore() {
    this.limit += 20;
    this.loadMatches();
  }

  loadRunning() {
    this.gameService.getRunningMatches().subscribe({
      next: (matches) => {
        this.runningMatches = matches;
        this.cdr.detectChanges();
      },
      error: () => {
        this.runningMatches = [];
        this.cdr.detectChanges();
      },
    });
  }

  viewMatch(id: string) {
    this.router.navigate(['/match', id]);
  }

  onMatchCreated(config: MatchConfig) {
    this.gameService.createMatch(config).subscribe((res) => {
      this.showStartModal = false;
      this.router.navigate(['/match', res.match_id]);
    });
  }
}
