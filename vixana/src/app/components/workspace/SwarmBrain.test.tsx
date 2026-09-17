import { render, screen } from '@testing-library/react';
import { SwarmBrain } from './SwarmBrain';
import { expect, describe, it } from 'vitest';

describe('SwarmBrain', () => {
  it('renders active node and neural activity correctly', () => {
    const { container } = render(
      <SwarmBrain
        currentStage="modeling-lab"
        status="running"
        activeAgents={["MLReflectionAgent", "VixanaSupervisor"]}
      />
    );
    
    expect(screen.getByText('Brain V2')).toBeInTheDocument();
    expect(screen.getByText('Three-stage runtime')).toBeInTheDocument();
    
    // Status text
    expect(screen.getByText('running')).toBeInTheDocument();

    // Contains svg
    expect(container.querySelector('svg')).toBeInTheDocument();
    expect(screen.getByText('Reflection')).toBeInTheDocument();
  });

  it('blocked state uses warning visuals', () => {
    render(<SwarmBrain currentStage="data-reasoning" status="blocked" />);
    
    const statusPill = screen.getByText('blocked');
    expect(statusPill).toHaveClass('text-red-400');
  });

  it('complete state stabilizes', () => {
    render(<SwarmBrain currentStage="export" status="complete" />);
    
    const statusPill = screen.getByText('complete');
    expect(statusPill).toHaveClass('text-white');
  });
});
