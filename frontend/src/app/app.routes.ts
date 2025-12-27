import { Routes } from '@angular/router';
import { Layout } from './components/layout/layout';
import { Dashboard } from './components/dashboard/dashboard';
import { GameView } from './components/game-view/game-view';

export const routes: Routes = [
    {
        path: '',
        component: Layout,
        children: [
            { path: '', component: Dashboard },
            { path: 'match/:id', component: GameView }
        ]
    }
];
