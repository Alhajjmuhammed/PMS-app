import { act, fireEvent, render, screen } from '@testing-library/react';
import LoadFailed from '@/components/LoadFailed';
import { EmptyState, StatCard } from '@/components/ui';
import { loadFailed, loadWorked, useLoadTries } from '../loadFailures';

const Icon = () => null;
const Page = () => <><LoadFailed /><EmptyState icon={Icon} title="No rooms found" text="Add one" /><i>{`tries ${useLoadTries()}`}</i></>;
const here = () => window.location.pathname;

describe('data that could not be loaded', () => {
  it('is said for as long as it is missing, and an empty list is not called empty', () => {
    render(<Page />);
    expect(screen.queryByRole('alert')).toBeNull();
    act(() => loadFailed('/api/v1/rooms/?page=1', here()));
    expect(screen.getByRole('alert').textContent).toMatch(/could be loaded/);
    expect(screen.queryByText('No rooms found')).toBeNull();
    expect(screen.queryByText('Add one')).toBeNull();
    act(() => loadWorked('/api/v1/rooms/?page=2'));
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByText('No rooms found')).toBeTruthy();
  });

  it('a nought is not shown as a figure while the data is missing', () => {
    render(<><StatCard label="Revenue" value="TZS 0" hint="nothing yet" /><StatCard label="Rooms" value={12} /></>);
    expect(screen.getByText('TZS 0')).toBeTruthy();
    act(() => loadFailed('/api/v1/rooms/', here()));
    expect(screen.queryByText('TZS 0')).toBeNull();
    expect(screen.queryByText('nothing yet')).toBeNull();
    expect(screen.getByText('—')).toBeTruthy();
    expect(screen.getByText('12')).toBeTruthy();
    act(() => loadWorked('/api/v1/rooms/'));
    expect(screen.getByText('TZS 0')).toBeTruthy();
  });

  it('ignores background questions and answers for a page already left', () => {
    render(<Page />);
    act(() => { loadFailed('/api/v1/auth/me/', here()); loadFailed('/api/v1/rooms/', '/somewhere-else'); });
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('Try again loads the page anew', () => {
    render(<Page />);
    act(() => loadFailed('/api/v1/rooms/', here()));
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByText('tries 1')).toBeTruthy();
  });
});
