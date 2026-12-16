import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import api from '../api';
import CalendarPage from '@/app/reservations/calendar/page';

jest.mock('@/components/Layout', () => ({ __esModule: true, default: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
jest.mock('@/contexts/AuthContext', () => ({ usePermissions: () => ({ permissions: new Set(), can: () => true }), useAuth: () => ({}) }));
jest.mock('next/navigation', () => ({ useRouter: () => ({ push: jest.fn() }) }));
jest.mock('../api', () => ({ __esModule: true, default: { get: jest.fn() } }));

/** A slow answer about the month that was left must not replace the month on the screen. */
it('the last question wins, whatever answer comes first', async () => {
  const answers: ((v: unknown) => void)[] = [];
  (api.get as jest.Mock).mockImplementation(() => new Promise((ok) => { answers.push(ok); }));
  render(<CalendarPage />);
  fireEvent.click(screen.getByTitle('Next month'));
  await waitFor(() => expect(answers).toHaveLength(2));
  const from = (n: number) => (api.get as jest.Mock).mock.calls[n][1].params.check_in_date__gte;
  const stay = (n: number, id: number) => ({ id, status: 'CONFIRMED', check_in_date: from(n), check_out_date: `${from(n).slice(0, 8)}03`, guest: { first_name: 'A' }, rooms: [] });
  await act(async () => { answers[1]({ data: { results: [stay(1, 2)] } }); });
  expect(screen.getByText(/: 1 reservations/)).toBeTruthy();
  await act(async () => { answers[0]({ data: { results: [stay(0, 1), stay(0, 3)] } }); });
  expect(screen.getByText(/: 1 reservations/)).toBeTruthy();
});
