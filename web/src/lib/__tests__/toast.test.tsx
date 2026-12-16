import { act, render, screen } from '@testing-library/react';
import { Toast } from '@/components/ui';

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

it('an error can be read although the timer of an older message takes it away', () => {
  const page = render(<Toast toast={{ msg: 'Saved', ok: true }} />);
  page.rerender(<Toast toast={{ msg: 'The room is taken', ok: false }} />);
  page.rerender(<Toast toast={null} />);
  act(() => { jest.advanceTimersByTime(7000); });
  expect(screen.getByRole('alert').textContent).toContain('The room is taken');
  act(() => { jest.advanceTimersByTime(1500); });
  expect(screen.queryByRole('alert')).toBeNull();
});
