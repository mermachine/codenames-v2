import { CodenamesState, Turn, CardType, Team, Phase } from '../models';

export class GameLogic {
    static getInitialState(data: any): CodenamesState {
        // Construct a clean initial state from the raw record data
        return {
            words: data.words,
            assignments: data.assignments,
            revealed: {}, // Nothing revealed at start
            current_team: data.starting_team,
            phase: 'SPYMASTER',
            current_clue: null,
            guesses_remaining: 0,
            starting_team: data.starting_team,
            consecutive_passes: 0,
            // Calculate counts
            red_remaining: Object.values(data.assignments).filter(t => t === 'RED').length,
            blue_remaining: Object.values(data.assignments).filter(t => t === 'BLUE').length
        };
    }

    static calculateStateAtTurn(initialState: CodenamesState, transcript: Turn[], turnIndex: number): CodenamesState {
        // Deep copy starting state
        let state: CodenamesState = JSON.parse(JSON.stringify(initialState));

        // Apply turns up to (and including) turnIndex
        // If turnIndex is -1, return initial state
        for (let i = 0; i <= turnIndex; i++) {
            if (i >= transcript.length) break;
            state = this.applyTurn(state, transcript[i]);
        }

        return state;
    }

    private static applyTurn(state: CodenamesState, turn: Turn): CodenamesState {
        // Logic depends on Role
        // SPYMASTER action: "word count"
        if (turn.role.includes('SPY')) {
            // Parse clue
            const [word, countStr] = turn.content.split(' ');
            const count = parseInt(countStr);

            state.phase = 'GUESSER';
            state.current_clue = { clue: word, count: count };
            state.guesses_remaining = count + 1; // Basic rule: clue + 1 extra guess
        }
        // GUESSER action: "WORD" or "PASS"
        else if (turn.role.includes('GUESS')) {
            const guess = turn.content;

            if (guess === 'PASS') {
                this.endTurn(state);
            } else {
                // It's a guess
                const word = guess;
                const cardType = state.assignments[word];

                // Reveal logic
                if (word in state.assignments) {
                    state.revealed[word] = cardType;

                    // Update counts
                    if (cardType === 'RED') state.red_remaining--;
                    if (cardType === 'BLUE') state.blue_remaining--;

                    // Turn ending logic
                    if (cardType === state.current_team) {
                        // Correct guess
                        state.guesses_remaining--;
                        if (state.guesses_remaining <= 0) {
                            this.endTurn(state);
                        }
                    } else {
                        // Wrong guess (Opponent, Neutral, Assassin) -> End Turn immediately
                        // (Assassin instant loss would be handled by game engine, here we just follow transcript)
                        this.endTurn(state);
                    }
                }
            }
        }

        return state;
    }

    private static endTurn(state: CodenamesState) {
        state.phase = 'SPYMASTER';
        state.current_clue = null;
        state.guesses_remaining = 0;
        state.current_team = state.current_team === 'RED' ? 'BLUE' : 'RED';
    }
}
