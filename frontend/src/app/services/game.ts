import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import {
  AnalysisResult,
  GameRecord,
  GameSummary,
  MatchConfig,
  MatchCreateResponse,
  MatchStatus,
} from '../models';

@Injectable({
  providedIn: 'root',
})
export class GameService {
  constructor(private http: HttpClient) {}

  listMatches(limit?: number): Observable<GameSummary[]> {
    let params = new HttpParams();
    if (limit) {
      params = params.set('limit', limit);
    }
    return this.http.get<GameSummary[]>('/api/matches', { params });
  }

  getMatch(id: string): Observable<GameRecord> {
    return this.http.get<GameRecord>(`/api/matches/${id}`);
  }

  getRunningMatches(): Observable<MatchStatus[]> {
    return this.http.get<MatchStatus[]>('/api/matches/running/list');
  }

  createMatch(config: MatchConfig): Observable<MatchCreateResponse> {
    return this.http.post<MatchCreateResponse>('/api/matches', config);
  }

  analyzeMatch(id: string, turn?: number): Observable<AnalysisResult> {
    let params = new HttpParams();
    if (turn !== undefined) {
      params = params.set('turn', turn);
    }
    return this.http.post<AnalysisResult>(`/api/matches/${id}/analyze`, null, { params });
  }
}
