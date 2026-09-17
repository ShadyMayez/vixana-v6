import { render, screen, fireEvent } from '@testing-library/react';
import { ReasoningTimeline } from './ReasoningTimeline';
import { TimelineStage } from '../../types/workspace';
import { expect, describe, it } from 'vitest';

describe('ReasoningTimeline', () => {
  const mockStages: TimelineStage[] = [
    { id: 'data-reasoning', title: 'Data Reasoning', status: 'complete', summary: 'Done', body: '', warnings: [], rawOutput: [] },
    { id: 'modeling-lab', title: 'Modeling Lab', status: 'running', summary: 'Thinking...', body: '', warnings: [], rawOutput: [] },
    { id: 'advanced-lab', title: 'Advanced Lab', status: 'idle', summary: 'Waiting...', body: '', warnings: [], rawOutput: [] },
  ];

  it('only one stage auto-opens (running by default)', () => {
    const { container } = render(<ReasoningTimeline stages={mockStages} />);
    const buttons = screen.getAllByRole('button', { name: /Data Reasoning|Modeling Lab|Advanced Lab/i });
    
    // Collapsible uses aria-expanded
    expect(buttons[0]).toHaveAttribute('aria-expanded', 'false');
    expect(buttons[1]).toHaveAttribute('aria-expanded', 'true');
    expect(buttons[2]).toHaveAttribute('aria-expanded', 'false');
  });

  it('blocked stage remains open by default', () => {
    const blockedStages: TimelineStage[] = [
      { id: 'data-reasoning', title: 'Data Reasoning', status: 'blocked', summary: 'Blocked', body: '', warnings: [], rawOutput: [] },
      { id: 'modeling-lab', title: 'Modeling Lab', status: 'idle', summary: 'Waiting...', body: '', warnings: [], rawOutput: [] },
      { id: 'advanced-lab', title: 'Advanced Lab', status: 'idle', summary: 'Waiting...', body: '', warnings: [], rawOutput: [] },
    ];
    render(<ReasoningTimeline stages={blockedStages} />);
    
    const buttons = screen.getAllByRole('button', { name: /Data Reasoning|Modeling Lab|Advanced Lab/i });
    expect(buttons[0]).toHaveAttribute('aria-expanded', 'true');
    expect(buttons[1]).toHaveAttribute('aria-expanded', 'false');
    expect(buttons[2]).toHaveAttribute('aria-expanded', 'false');
  });

  it('completed stages can be reopened manually', () => {
    render(<ReasoningTimeline stages={mockStages} />);
    const buttons = screen.getAllByRole('button', { name: /Data Reasoning|Modeling Lab|Advanced Lab/i });
    
    expect(buttons[0]).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(buttons[0]);
    expect(buttons[0]).toHaveAttribute('aria-expanded', 'true');
  });
});
