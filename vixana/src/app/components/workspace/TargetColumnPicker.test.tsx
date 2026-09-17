import { render, screen, fireEvent } from '@testing-library/react';
import { TargetColumnPicker } from './TargetColumnPicker';
import { ColumnPreview } from '../../types/workspace';
import { expect, describe, it, vi } from 'vitest';

describe('TargetColumnPicker', () => {
  const mockColumns = ['Id', 'Drafted', 'Age'];
  const mockPreviews: Record<string, ColumnPreview> = {
    'Id': { name: 'Id', inferredType: 'numeric', badges: ['id-like', 'avoid'], sampleUniqueRatio: 1, sampleDistinctCount: 100 },
    'Drafted': { name: 'Drafted', inferredType: 'boolean', badges: ['recommended', 'suspicious'], sampleUniqueRatio: 0.9, sampleDistinctCount: 90 },
    'Age': { name: 'Age', inferredType: 'numeric', badges: [], sampleUniqueRatio: 0.1, sampleDistinctCount: 10 },
  };

  it('renders correctly and opens popover', () => {
    render(<TargetColumnPicker columns={mockColumns} previews={mockPreviews} selected="" onSelect={() => {}} />);
    const trigger = screen.getByRole('combobox');
    expect(trigger).toBeInTheDocument();
    
    fireEvent.click(trigger);
    expect(screen.getByPlaceholderText('Search columns...')).toBeInTheDocument();
  });

  it('renders badges including avoid/id-like and suspicious/recommended', () => {
    render(<TargetColumnPicker columns={mockColumns} previews={mockPreviews} selected="" onSelect={() => {}} />);
    fireEvent.click(screen.getByRole('combobox'));
    
    expect(screen.getByText('id-like')).toBeInTheDocument();
    expect(screen.getByText('avoid')).toBeInTheDocument();
    expect(screen.getByText('recommended')).toBeInTheDocument();
    expect(screen.getByText('suspicious')).toBeInTheDocument();
  });

  it('allows selection and calls onSelect', () => {
    const handleSelect = vi.fn();
    render(<TargetColumnPicker columns={mockColumns} previews={mockPreviews} selected="" onSelect={handleSelect} />);
    
    fireEvent.click(screen.getByRole('combobox'));
    fireEvent.click(screen.getByText('Drafted'));
    
    expect(handleSelect).toHaveBeenCalledWith('Drafted');
  });
});
