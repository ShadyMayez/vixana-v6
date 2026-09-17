import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { useReasoningTimeline } from './useReasoningTimeline';
import { RunStatus } from '../types/workspace';

function baseStatus(overrides: Partial<RunStatus>): RunStatus {
  return {
    stage: 'stage_2_modeling',
    accuracy_so_far: 0.72,
    elapsed_seconds: 12,
    agent_messages: [],
    best_model_name: 'HistGradientBoosting',
    active_agent_count: 1,
    best_score: 0.72,
    architecture_mode: 'v4_pipeline',
    v4_round: 2,
    v4_queue: {
      total: 4,
      pending: 2,
      completed: 2,
      experiments: [],
    },
    error: null,
    ...overrides,
  };
}

function TimelineHarness({ status }: { status: RunStatus }) {
  const stages = useReasoningTimeline(status, 'running');
  return (
    <div>
      {stages.map((stage) => (
        <section key={stage.id} aria-label={stage.title}>
          <p>{stage.summary}</p>
          <p>{stage.body}</p>
          {stage.rawOutput.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </section>
      ))}
    </div>
  );
}

describe('useReasoningTimeline HPO evidence', () => {
  it('shows running HPO state with active trial evidence', () => {
    render(
      <TimelineHarness
        status={baseStatus({
          hpo_status: {
            status: 'running',
            requested_trials: 8,
            completed_trials: 3,
            best_cv_score: 0.791,
            search_backend: 'optuna',
          },
          hpo_active_trial: { trial_number: 3, score: 0.791 },
          hpo_best_cv_score: 0.791,
        })}
      />,
    );

    expect(screen.getByText(/HPO running via optuna: 3\/8 trials best CV 79.10% active trial 3/i)).toBeInTheDocument();
    expect(screen.getByText(/HPO: running, best CV 79.10%/i)).toBeInTheDocument();
  });

  it('shows fallback and timeout HPO states without breaking the V4 timeline', () => {
    render(
      <TimelineHarness
        status={baseStatus({
          hpo_status: {
            status: 'timeout',
            requested_trials: 12,
            completed_trials: 5,
            best_cv_score: 0.782,
            search_backend: 'randomized_search',
            fallback_used: true,
            stop_reason: 'timeout_or_budget_exhausted',
          },
          hpo_best_cv_score: 0.782,
          hpo_stop_reason: 'timeout_or_budget_exhausted',
        })}
      />,
    );

    expect(screen.getByText(/HPO timeout via randomized search: 5\/12 trials best CV 78.20% using fallback/i)).toBeInTheDocument();
    expect(screen.getByText(/HPO stop reason: timeout or budget exhausted/i)).toBeInTheDocument();
  });

  it('shows skipped HPO as explicit evidence instead of silence', () => {
    render(
      <TimelineHarness
        status={baseStatus({
          hpo_status: {
            status: 'skipped',
            requested_trials: 1,
            completed_trials: 0,
            search_backend: 'none',
            stop_reason: 'hpo_trials_not_requested',
          },
          hpo_stop_reason: 'hpo_trials_not_requested',
        })}
      />,
    );

    expect(screen.getByText(/HPO skipped via none: 0\/1 trials/i)).toBeInTheDocument();
    expect(screen.getByText(/HPO stop reason: hpo trials not requested/i)).toBeInTheDocument();
  });

  it('shows big awareness consensus and coding-agent state in the timeline', () => {
    render(
      <TimelineHarness
        status={baseStatus({
          awareness_status: {
            status: 'ready',
            proposal_count: 5,
            confidence: 0.81,
          },
          team_consensus: {
            recommended_next_action: 'request_stage3_gate',
            blocked_actions: ['enter_stage3_without_gate'],
          },
          coding_agent_status: {
            status: 'ready_no_patch_intents',
          },
        })}
      />,
    );

    expect(screen.getByText(/Awareness ready with 5 proposals at 81% confidence/i)).toBeInTheDocument();
    expect(screen.getByText(/Consensus next action: request stage3 gate/i)).toBeInTheDocument();
    expect(screen.getByText(/Coding agent: ready no patch intents/i)).toBeInTheDocument();
  });
});
