// Codenames v2 Frontend JavaScript

// API utilities
async function fetchAPI(endpoint, options = {}) {
    const response = await fetch(endpoint, {
        ...options,
        headers: {
            'Content-Type': 'application/json',
            ...options.headers,
        },
    });

    if (!response.ok) {
        const error = await response.json();
        throw new Error(error.detail || error.error || 'API request failed');
    }

    return response.json();
}

// Archive browser page
if (window.location.pathname === '/') {
    let refreshInterval;

    async function loadMatches() {
        try {
            const matches = await fetchAPI('/api/matches?limit=20');
            displayMatches(matches);
        } catch (error) {
            document.getElementById('matchesList').innerHTML =
                `<p class="error">Error loading matches: ${error.message}</p>`;
        }
    }

    async function loadRunningMatches() {
        try {
            const matches = await fetchAPI('/api/matches/running/list');
            displayRunningMatches(matches);
        } catch (error) {
            console.error('Error loading running matches:', error);
        }
    }

    function displayRunningMatches(matches) {
        const container = document.getElementById('runningMatchesList');

        if (matches.length === 0) {
            container.innerHTML = '<p class="empty-state">No matches currently running</p>';
            return;
        }

        container.innerHTML = matches.map(match => `
            <div class="match-card running">
                <div class="match-header">
                    <span class="match-id">${match.match_id.substring(0, 8)}...</span>
                    <span class="badge running">RUNNING</span>
                </div>
                <div class="match-info">
                    <span>Started: ${new Date(match.started_at).toLocaleString()}</span>
                    <span>Turns: ${match.turn_count}</span>
                </div>
                <div class="match-actions">
                    <a href="/live/${match.match_id}" class="btn-small">Watch Live</a>
                </div>
            </div>
        `).join('');
    }

    function displayMatches(matches) {
        const container = document.getElementById('matchesList');

        if (matches.length === 0) {
            container.innerHTML = '<p class="empty-state">No archived matches yet</p>';
            return;
        }

        container.innerHTML = matches.map(match => {
            const winner = match.winner || 'None';
            const winnerClass = winner.toLowerCase();

            return `
                <div class="match-card">
                    <div class="match-header">
                        <span class="match-id">${match.match_id.substring(0, 8)}...</span>
                        <span class="badge ${winnerClass}">${winner} WIN</span>
                    </div>
                    <div class="match-info">
                        <span>Date: ${new Date(match.ended_at).toLocaleString()}</span>
                        <span>Turns: ${match.transcript?.length || 0}</span>
                    </div>
                    <div class="match-actions">
                        <button class="btn-small" onclick="viewDetails('${match.match_id}')">View Details</button>
                    </div>
                </div>
            `;
        }).join('');
    }

    async function viewDetails(matchId) {
        const modal = document.getElementById('detailsModal');
        const container = document.getElementById('matchDetails');

        modal.style.display = 'block';
        container.innerHTML = '<p class="loading">Loading match details...</p>';

        try {
            const match = await fetchAPI(`/api/matches/${matchId}`);
            displayMatchDetails(match);
        } catch (error) {
            container.innerHTML = `<p class="error">Error loading match: ${error.message}</p>`;
        }
    }

    function displayMatchDetails(match) {
        const container = document.getElementById('matchDetails');

        const winner = match.winner || 'None';
        const transcript = match.transcript || [];

        container.innerHTML = `
            <div class="details-summary">
                <p><strong>Match ID:</strong> ${match.match_id}</p>
                <p><strong>Winner:</strong> ${winner}</p>
                <p><strong>Started:</strong> ${new Date(match.started_at).toLocaleString()}</p>
                <p><strong>Ended:</strong> ${new Date(match.ended_at).toLocaleString()}</p>
                <p><strong>Turns:</strong> ${transcript.length}</p>
            </div>

            <h3>Transcript</h3>
            <div class="transcript-details">
                ${transcript.map((turn, i) => `
                    <div class="turn">
                        <div class="turn-header">
                            <span class="turn-number">Turn ${i + 1}</span>
                            <span class="turn-role ${turn.role.toLowerCase()}">${turn.role}</span>
                        </div>
                        <div class="turn-content">${turn.content}</div>
                        ${turn.thinking ? `
                            <details class="turn-thinking">
                                <summary>Thinking</summary>
                                <pre>${turn.thinking}</pre>
                            </details>
                        ` : ''}
                    </div>
                `).join('')}
            </div>
        `;
    }

    async function startMatch(config) {
        try {
            const response = await fetchAPI('/api/matches', {
                method: 'POST',
                body: JSON.stringify(config),
            });

            // Redirect to live view
            window.location.href = `/live/${response.match_id}`;
        } catch (error) {
            alert(`Failed to start match: ${error.message}`);
        }
    }

    // Modal handling
    const modal = document.getElementById('startMatchModal');
    const detailsModal = document.getElementById('detailsModal');
    const btn = document.getElementById('startMatchBtn');
    const spans = document.getElementsByClassName('close');

    btn.onclick = () => modal.style.display = 'block';

    Array.from(spans).forEach(span => {
        span.onclick = function() {
            this.parentElement.parentElement.style.display = 'none';
        };
    });

    window.onclick = (event) => {
        if (event.target === modal) {
            modal.style.display = 'none';
        }
        if (event.target === detailsModal) {
            detailsModal.style.display = 'none';
        }
    };

    document.getElementById('cancelBtn').onclick = () => {
        modal.style.display = 'none';
    };

    // Form submission
    document.getElementById('matchForm').onsubmit = async (e) => {
        e.preventDefault();

        const formData = new FormData(e.target);

        const getProvider = (model) => {
            if (model.startsWith('claude')) return 'anthropic';
            if (model.startsWith('gpt')) return 'openai';
            return 'anthropic';
        };

        const config = {
            red_spy: {
                model: formData.get('redSpy'),
                provider: getProvider(formData.get('redSpy')),
            },
            red_guesser: {
                model: formData.get('redGuesser'),
                provider: getProvider(formData.get('redGuesser')),
            },
            blue_spy: {
                model: formData.get('blueSpy'),
                provider: getProvider(formData.get('blueSpy')),
            },
            blue_guesser: {
                model: formData.get('blueGuesser'),
                provider: getProvider(formData.get('blueGuesser')),
            },
            theme: formData.get('theme'),
        };

        modal.style.display = 'none';
        await startMatch(config);
    };

    // Make viewDetails global
    window.viewDetails = viewDetails;

    // Initial load
    loadMatches();
    loadRunningMatches();

    // Auto-refresh every 5 seconds
    refreshInterval = setInterval(() => {
        loadMatches();
        loadRunningMatches();
    }, 5000);
}

// Live game page
if (window.location.pathname.startsWith('/live/')) {
    let ws = null;
    let reconnectAttempts = 0;
    const maxReconnectAttempts = 10;

    // Update match ID display
    document.getElementById('matchId').textContent = `Match: ${matchId.substring(0, 8)}...`;

    function updateConnectionStatus(connected) {
        const status = document.getElementById('connectionStatus');
        if (connected) {
            status.textContent = 'Connected';
            status.className = 'status connected';
        } else {
            status.textContent = 'Disconnected';
            status.className = 'status disconnected';
        }
    }

    function renderBoard(words, revealed) {
        const board = document.getElementById('board');
        board.innerHTML = '';

        words.forEach(word => {
            const card = document.createElement('div');
            card.className = 'card';
            card.textContent = word;

            if (revealed && revealed[word]) {
                const type = revealed[word].toLowerCase();
                card.classList.add('revealed', `revealed-${type}`);
            }

            board.appendChild(card);
        });
    }

    function updateScoreboard(state) {
        document.getElementById('redCount').textContent = state.red_remaining || 0;
        document.getElementById('blueCount').textContent = state.blue_remaining || 0;
    }

    function addTranscriptEntry(turn) {
        const transcript = document.getElementById('transcript');

        // Remove empty state if present
        const emptyState = transcript.querySelector('.empty-state');
        if (emptyState) {
            emptyState.remove();
        }

        const entry = document.createElement('div');
        entry.className = 'turn';

        const role = turn.role.toLowerCase();

        entry.innerHTML = `
            <div class="turn-header">
                <span class="turn-number">Turn ${turn.turn_number}</span>
                <span class="turn-role ${role}">${turn.role}</span>
            </div>
            <div class="turn-content">${turn.content}</div>
            ${turn.thinking ? `
                <details class="turn-thinking">
                    <summary>Thinking</summary>
                    <pre>${turn.thinking}</pre>
                </details>
            ` : ''}
        `;

        transcript.appendChild(entry);
        transcript.scrollTop = transcript.scrollHeight;
    }

    function showGameEnd(winner, interrupted, error) {
        const overlay = document.getElementById('gameEndOverlay');
        const title = document.getElementById('gameEndTitle');
        const message = document.getElementById('gameEndMessage');

        if (error) {
            title.textContent = 'Game Error';
            message.textContent = `Error: ${error}`;
        } else if (interrupted) {
            title.textContent = 'Game Interrupted';
            message.textContent = 'The match was interrupted before completion.';
        } else if (winner) {
            title.textContent = `${winner} Wins!`;
            message.textContent = `Congratulations to the ${winner} team!`;
            overlay.className = `game-end-overlay ${winner.toLowerCase()}`;
        } else {
            title.textContent = 'Game Over';
            message.textContent = 'Match ended in a draw.';
        }

        overlay.classList.remove('hidden');
    }

    function connectWebSocket() {
        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrl = `${protocol}//${window.location.host}/api/matches/${matchId}/live`;

        ws = new WebSocket(wsUrl);

        ws.onopen = () => {
            console.log('WebSocket connected');
            updateConnectionStatus(true);
            reconnectAttempts = 0;
        };

        ws.onmessage = (event) => {
            const message = JSON.parse(event.data);
            console.log('WebSocket message:', message);

            switch (message.type) {
                case 'connected':
                    console.log('Connected to match:', message.match_id);
                    break;

                case 'game_start':
                    console.log('Game started');
                    break;

                case 'turn':
                    if (message.state) {
                        renderBoard(message.state.words, message.state.revealed);
                        updateScoreboard(message.state);
                    }
                    addTranscriptEntry(message);
                    break;

                case 'game_end':
                    showGameEnd(message.winner, message.interrupted, message.error);
                    break;

                case 'error':
                    console.error('WebSocket error:', message.error);
                    break;
            }
        };

        ws.onerror = (error) => {
            console.error('WebSocket error:', error);
            updateConnectionStatus(false);
        };

        ws.onclose = () => {
            console.log('WebSocket closed');
            updateConnectionStatus(false);

            // Attempt to reconnect
            if (reconnectAttempts < maxReconnectAttempts) {
                reconnectAttempts++;
                const delay = Math.min(1000 * Math.pow(2, reconnectAttempts), 30000);
                console.log(`Reconnecting in ${delay}ms (attempt ${reconnectAttempts}/${maxReconnectAttempts})`);
                setTimeout(connectWebSocket, delay);
            }
        };
    }

    // Transcript toggle
    document.getElementById('toggleTranscript').onclick = () => {
        const transcript = document.getElementById('transcript');
        const btn = document.getElementById('toggleTranscript');

        if (transcript.style.display === 'none') {
            transcript.style.display = 'block';
            btn.textContent = 'Hide';
        } else {
            transcript.style.display = 'none';
            btn.textContent = 'Show';
        }
    };

    // Connect on page load
    connectWebSocket();
}
