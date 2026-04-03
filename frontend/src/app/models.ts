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

// --- Match creation ---

export interface AgentConfig {
    model: string;
    provider: 'anthropic' | 'openai' | 'openrouter';
    base_url?: string;
    timeout?: number;
    transcript_window?: number;
    use_tool_calls?: boolean;
}

export interface MatchConfig {
    red_spy: AgentConfig;
    red_guesser: AgentConfig;
    blue_spy: AgentConfig;
    blue_guesser: AgentConfig;
    theme?: string;
    clue_rules?: 'strict' | 'monitor' | 'off';
}

export interface MatchCreateResponse {
    match_id: string;
    status: string;
}

// --- Embedding analysis ---

export interface WordScore {
    word: string;
    similarity: number;
    rank: number;
    card_type: CardType | 'ASSASSIN';
    is_target: boolean;
    was_guessed: boolean;
}

export interface ClueAnalysis {
    clue: string;
    count: number;
    team: Team;
    targets: string[] | null;
    guesses: string[];
    board_ranking: WordScore[];
    target_avg_similarity: number | null;
    target_avg_rank: number | null;
    assassin_similarity: number | null;
    assassin_rank: number | null;
    safety_gap: number | null;
    tightness: number | null;
    embedding_model: string;
}

export interface AnalysisResult {
    match_id: string;
    embedding_model: string;
    clues: ClueAnalysis[];
}

// --- WebSocket messages ---

export interface WsConnectedMessage {
    type: 'connected';
    match_id: string;
}

export interface WsTurnMessage {
    type: 'turn';
    turn_number: number;
    role: string;
    content: string;
    thinking: string | null;
    state: {
        red_remaining: number;
        blue_remaining: number;
        consecutive_passes: number;
        revealed: Record<string, CardType>;
        words: string[];
        current_team: Team;
        current_phase: Phase;
    };
}

export interface WsGameEndMessage {
    type: 'game_end';
    match_id: string;
    winner: Team | null;
    interrupted: boolean;
    error: string | null;
    ended_at: string;
}

export interface WsErrorMessage {
    type: 'error';
    message: string;
}

export type WebSocketMessage =
    | WsConnectedMessage
    | WsTurnMessage
    | WsGameEndMessage
    | WsErrorMessage;
