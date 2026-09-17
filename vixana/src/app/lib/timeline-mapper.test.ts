import { describe, it, expect } from 'vitest';
import { mapBackendStageToTimeline, detectBlockedTargetGuard } from './timeline-mapper';
import { RunStatus } from '../types/workspace';

describe('timeline-mapper', () => {
  it('maps backend blocked target-guard messages into Target Guard detection', () => {
    const status: RunStatus = {
      stage: 'running',
      accuracy_so_far: 0,
      elapsed_seconds: 0,
      agent_messages: ['Agent: Target guard blocked execution'],
      best_model_name: null,
      active_agent_count: 1,
      error: null
    };
    expect(detectBlockedTargetGuard(status)).toBe(true);

    const status2: RunStatus = {
      ...status,
      stage: 'blocked'
    };
    expect(detectBlockedTargetGuard(status2)).toBe(true);
  });

  it('aggregates data reasoning stages into Data Reasoning', () => {
    expect(mapBackendStageToTimeline('skill_injection')).toBe('data-reasoning');
    expect(mapBackendStageToTimeline('memory_recall')).toBe('data-reasoning');
    expect(mapBackendStageToTimeline('hypothesis')).toBe('data-reasoning');
  });

  it('aggregates sherlock/search/timeseries to Data Reasoning', () => {
    expect(mapBackendStageToTimeline('sherlock')).toBe('data-reasoning');
    expect(mapBackendStageToTimeline('search')).toBe('data-reasoning');
    expect(mapBackendStageToTimeline('timeseries')).toBe('data-reasoning');
  });

  it('maps finalizing/report/completed to export', () => {
    expect(mapBackendStageToTimeline('finalizing')).toBe('export');
    expect(mapBackendStageToTimeline('report')).toBe('export');
    expect(mapBackendStageToTimeline('completed')).toBe('export');
  });

  it('maps stuck_sign, swarm, and custom_model_lab into Advanced Lab', () => {
    expect(mapBackendStageToTimeline('stuck_sign')).toBe('advanced-lab');
    expect(mapBackendStageToTimeline('swarm')).toBe('advanced-lab');
    expect(mapBackendStageToTimeline('custom_model_lab')).toBe('advanced-lab');
  });

  it('maps Brain V2 executor stages into visible timeline stages', () => {
    expect(mapBackendStageToTimeline('stage_1_data_reasoning')).toBe('data-reasoning');
    expect(mapBackendStageToTimeline('stage_2_modeling')).toBe('modeling-lab');
    expect(mapBackendStageToTimeline('stage_3_advanced_lab')).toBe('advanced-lab');
    expect(mapBackendStageToTimeline('brain_v2_executor')).toBe('modeling-lab');
  });
});
