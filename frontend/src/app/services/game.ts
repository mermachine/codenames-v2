import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { GameRecord, GameSummary, MatchStatus } from '../models';

@Injectable({
  providedIn: 'root'
})
export class GameService {
  constructor(private http: HttpClient) { }

  listMatches(): Observable<GameSummary[]> {
    // Note: The backend endpoint is '/api/matches' (GET)
    // It returns GameSummary objects (from index.jsonl)
    return this.http.get<GameSummary[]>('/api/matches');
  }

  getMatch(id: string): Observable<GameRecord> {
    return this.http.get<GameRecord>(`/api/matches/${id}`);
  }

  getRunningMatches(): Observable<any[]> {
    return this.http.get<any[]>('/api/matches/running/list');
  }
}
