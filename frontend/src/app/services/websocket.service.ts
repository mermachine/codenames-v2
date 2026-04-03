import { Injectable } from '@angular/core';
import { Observable, Subject } from 'rxjs';
import { WebSocketMessage } from '../models';

@Injectable({
  providedIn: 'root',
})
export class WebSocketService {
  private socket: WebSocket | null = null;

  connect(matchId: string): Observable<WebSocketMessage> {
    const subject = new Subject<WebSocketMessage>();

    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${protocol}//${location.host}/api/matches/${matchId}/live`;

    this.disconnect();
    this.socket = new WebSocket(url);

    this.socket.onmessage = (event) => {
      const message: WebSocketMessage = JSON.parse(event.data);
      subject.next(message);
      if (message.type === 'game_end') {
        subject.complete();
      }
    };

    this.socket.onerror = () => {
      subject.error(new Error('WebSocket connection error'));
    };

    this.socket.onclose = () => {
      subject.complete();
    };

    return subject.asObservable();
  }

  disconnect(): void {
    if (this.socket) {
      this.socket.close();
      this.socket = null;
    }
  }
}
