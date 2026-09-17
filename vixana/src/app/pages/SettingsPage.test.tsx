import { render, screen } from '@testing-library/react';
import { SettingsPage } from './SettingsPage';
import { expect, describe, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';

vi.mock('../hooks/useAuthSession', () => ({
  useAuthSession: () => ({
    session: { email: 'amina@proficient.ai', display_name: 'Dr. Amina Yusuf' },
    logout: vi.fn(),
  })
}));

vi.mock('../hooks/useWorkspaceSessions', () => ({
  useWorkspaceSessions: () => ({
    sessions: [
      { id: '1', status: 'completed', label: 'Dataset A', createdAt: '2023-01-01' }
    ]
  })
}));

vi.mock('../hooks/useHealth', () => ({
  useHealth: () => ({
    health: { ollama: true, gpu_available: true }
  })
}));

vi.mock('../hooks/useAppearancePrefs', () => ({
  useAppearancePrefs: () => ({
    prefs: { taskDefault: 'classification', motionIntensity: 'full' },
    updatePrefs: vi.fn()
  })
}));

describe('SettingsPage', () => {
  it('reads auth session and renders profile', () => {
    render(
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>
    );

    expect(screen.getByText('Dr. Amina Yusuf')).toBeInTheDocument();
    expect(screen.getByText('amina@proficient.ai')).toBeInTheDocument();
  });

  it('renders activity from persisted sessions', () => {
    render(
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>
    );

    // 1 run created, 1 completed
    expect(screen.getByText('Runs created').nextElementSibling).toHaveTextContent('1');
    expect(screen.getByText('Models trained').nextElementSibling).toHaveTextContent('1');
  });

  it('model history table renders session', () => {
    render(
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>
    );

    expect(screen.getByText('Dataset A')).toBeInTheDocument();
    expect(screen.getByText('completed')).toBeInTheDocument();
  });
});
