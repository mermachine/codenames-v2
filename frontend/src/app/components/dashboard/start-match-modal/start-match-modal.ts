import { Component, EventEmitter, Output } from '@angular/core';
import { ReactiveFormsModule, FormBuilder, FormGroup } from '@angular/forms';
import { MatchConfig } from '../../../models';

interface ModelOption {
  label: string;
  model: string;
  provider: 'anthropic' | 'openai' | 'openrouter';
}

const MODEL_OPTIONS: ModelOption[] = [
  { label: 'Random Agent', model: 'random', provider: 'anthropic' },
  { label: 'Claude 3.5 Haiku', model: 'claude-3-5-haiku-20241022', provider: 'anthropic' },
  { label: 'Claude 3.5 Sonnet', model: 'claude-3-5-sonnet-20241022', provider: 'anthropic' },
  { label: 'GPT-4o Mini', model: 'gpt-4o-mini', provider: 'openai' },
  { label: 'GPT-4o', model: 'gpt-4o', provider: 'openai' },
];

@Component({
  selector: 'app-start-match-modal',
  standalone: true,
  imports: [ReactiveFormsModule],
  templateUrl: './start-match-modal.html',
  styleUrl: './start-match-modal.css',
})
export class StartMatchModal {
  @Output() matchCreated = new EventEmitter<MatchConfig>();
  @Output() closed = new EventEmitter<void>();

  models = MODEL_OPTIONS;
  form: FormGroup;

  constructor(fb: FormBuilder) {
    this.form = fb.group({
      red_spy: [0],
      red_guesser: [0],
      blue_spy: [0],
      blue_guesser: [0],
      theme: ['default'],
      clue_rules: ['monitor'],
    });
  }

  submit() {
    const v = this.form.value;
    const config: MatchConfig = {
      red_spy: { model: this.models[v.red_spy].model, provider: this.models[v.red_spy].provider },
      red_guesser: { model: this.models[v.red_guesser].model, provider: this.models[v.red_guesser].provider },
      blue_spy: { model: this.models[v.blue_spy].model, provider: this.models[v.blue_spy].provider },
      blue_guesser: { model: this.models[v.blue_guesser].model, provider: this.models[v.blue_guesser].provider },
      theme: v.theme,
      clue_rules: v.clue_rules,
    };
    this.matchCreated.emit(config);
  }
}
