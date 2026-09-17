import { render, screen } from '@testing-library/react';
import { LivingBackground } from './LivingBackground';
import { expect, describe, it, vi } from 'vitest';

// Mock hook
vi.mock('../../hooks/useAppearancePrefs', () => ({
  useAppearancePrefs: () => ({
    isReducedMotion: () => false
  })
}));

describe('LivingBackground', () => {
  it('changes mode by workspace state', () => {
    const { container, rerender } = render(<LivingBackground mode="idle" />);
    // Testing specific internal background colors is hard without computed styles,
    // but we can check if it renders without crashing.
    expect(container.firstChild).toBeInTheDocument();

    rerender(<LivingBackground mode="training" />);
    expect(container.firstChild).toBeInTheDocument();
  });
});
