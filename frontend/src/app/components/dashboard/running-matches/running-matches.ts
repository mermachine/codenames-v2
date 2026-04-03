import { Component, Input } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MatchStatus } from '../../../models';

@Component({
  selector: 'app-running-matches',
  standalone: true,
  imports: [RouterLink],
  templateUrl: './running-matches.html',
  styleUrl: './running-matches.css',
})
export class RunningMatches {
  @Input() matches: MatchStatus[] = [];
}
