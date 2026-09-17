import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { LoginPage } from './LoginPage';
import { expect, describe, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';

const mockLogin = vi.fn();
const mockSignup = vi.fn();
const mockNavigate = vi.fn();

vi.mock('../hooks/useAuthSession', () => ({
  useAuthSession: () => ({
    login: mockLogin,
    signup: mockSignup,
  })
}));

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom');
  return {
    ...actual as any,
    useNavigate: () => mockNavigate,
  };
});

describe('Auth flow', () => {
  it('sign-in calls backend and transitions', async () => {
    render(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>
    );
    
    // Default mode is signin
    const emailInput = screen.getAllByRole('textbox')[0]; // First textbox is email
    fireEvent.change(emailInput, { target: { value: 'test@example.com' } });
    
    // Assume second input is password
    const passInput = screen.getByLabelText(/Password/i);
    fireEvent.change(passInput, { target: { value: 'password123' } });

    const submitBtn = screen.getByRole('button', { name: /Sign in/i });
    fireEvent.click(submitBtn);

    expect(mockLogin).toHaveBeenCalledWith('test@example.com', 'password123');

    // Should transition route
    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith('/workspace');
    });
  });
});
