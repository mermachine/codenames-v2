export type Team = 'RED' | 'BLUE';
export type CardType = 'RED' | 'BLUE' | 'NEUTRAL' | 'ASSASSIN';
export type Phase = 'SPYMASTER' | 'GUESSER';

export interface CodenamesState {
    words: string[];
    assignments: Record<string, CardType>;
    revealed: Record<string, CardType>;
    current_team: Team;
    phase: Phase;
    current_clue: { clue: string; count: number } | null;
    guesses_remaining: number;
    starting_team: Team;
    consecutive_passes: number;
    red_remaining: number;
    blue_remaining: number;
}

export interface Turn {
    role: string;
    content: string;
    thinking?: string | null;
}

export interface MatchResult {
    winner: Team | null;
    final_revealed: Record<string, CardType>;
    interrupted: boolean;
    error?: string | null;
}

export interface GameRecord {
    match_id: string;
    timestamp: string;
    game_type: string;
    agents: Record<string, string>; // Role -> Agent Name
    initial_state: {
        words: string[];
        assignments: Record<string, CardType>;
        starting_team: Team;
    };
    transcript: Turn[];
    result: MatchResult;
}

export interface GameSummary {
    match_id: string;
    timestamp: string;
    game_type: string;
    agents: Record<string, string>;
    winner: Team | null;
    turns: number;
    interrupted: boolean;
}

export interface MatchStatus {
    match_id: string;
    status: 'running' | 'completed' | 'error';
    state?: CodenamesState;
    result?: MatchResult;
    transcript?: Turn[];
}
