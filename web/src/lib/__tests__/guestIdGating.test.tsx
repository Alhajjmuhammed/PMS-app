/**
 * Guest ID type / number are shown and sent only with 'guests.documents'
 * (owner decision, Dec 2026; backend/api/guest_id.py).
 */
import React from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { canSeeGuestId, withoutGuestIdUnlessAllowed } from '@/lib/guestId';
import { expand, ROLE_DEFAULTS } from '@/lib/permissions';

let perms = new Set<string>();

jest.mock('@/components/Layout', () => ({
  __esModule: true,
  default: ({ children }: any) => <div>{children}</div>,
}));

jest.mock('@/contexts/AuthContext', () => ({
  usePermissions: () => ({
    permissions: perms,
    can: (c: string) => perms.has(c),
    canAny: (...cs: string[]) => cs.some((c) => perms.has(c)),
    isSystemAdmin: false,
  }),
}));

const mockGuestService = {
  getAll: jest.fn(),
  create: jest.fn(),
  update: jest.fn(),
  delete: jest.fn(),
};
jest.mock('@/lib/services', () => ({
  get guestService() { return mockGuestService; },
}));

// eslint-disable-next-line import/first
import GuestsPage from '@/app/guests/page';

const WITH_ID = {
  id: 7, first_name: 'Ann', last_name: 'Lee', phone: '0712345678', email: 'ann@x.test',
  nationality: 'Kenyan', id_type: 'PASSPORT', id_number: 'PX998877', total_stays: 1,
};
// What the server answers to somebody without guests.documents: no ID keys at all.
const { id_type: _t, id_number: _n, ...WITHOUT_ID } = WITH_ID;

beforeEach(() => {
  jest.clearAllMocks();
  mockGuestService.update.mockResolvedValue({});
  mockGuestService.create.mockResolvedValue({});
});

async function renderAs(codes: string[], guest: any) {
  perms = expand(codes);
  mockGuestService.getAll.mockResolvedValue({ results: [guest] });
  render(<GuestsPage />);
  await screen.findAllByText('Ann Lee');
}

describe('helpers', () => {
  it('only guests.documents may see the ID', () => {
    expect(canSeeGuestId(expand(ROLE_DEFAULTS.FRONT_DESK))).toBe(true);
    expect(canSeeGuestId(expand(ROLE_DEFAULTS.MANAGER))).toBe(true);
    expect(canSeeGuestId(expand(ROLE_DEFAULTS.ACCOUNTANT))).toBe(false);
    expect(canSeeGuestId(new Set(['guests.view', 'guests.edit']))).toBe(false);
    expect(canSeeGuestId(null)).toBe(false);
  });

  it('drops the ID fields from a payload unless allowed', () => {
    const p = { first_name: 'A', id_type: '', id_number: '' };
    expect(withoutGuestIdUnlessAllowed(p, false)).toEqual({ first_name: 'A' });
    expect(withoutGuestIdUnlessAllowed(p, true)).toEqual(p);
  });
});

describe('guests page', () => {
  it('makes up no ID number for a new guest', async () => {
    await renderAs(['guests.edit', 'guests.documents'], WITH_ID);
    fireEvent.click(screen.getByRole('button', { name: /New Guest|Register/ }));
    const number = screen.getByPlaceholderText('As on the document; empty if not shown') as HTMLInputElement;
    expect(number.value).toBe('');
    const form = number.closest('form')!;
    form.querySelectorAll('input[required]').forEach((input) => fireEvent.change(input, { target: { value: '0712000000' } }));
    fireEvent.submit(form);
    await waitFor(() => expect(mockGuestService.create).toHaveBeenCalled());
    expect(mockGuestService.create.mock.calls[0][0].id_number).toBeUndefined();
  });

  it('shows the ID column, detail and form fields with guests.documents', async () => {
    await renderAs(['guests.edit', 'guests.documents'], WITH_ID);
    expect(screen.getByText('ID Number')).toBeInTheDocument();
    expect(screen.getByText('PX998877')).toBeInTheDocument();

    fireEvent.click(screen.getByTitle('Edit'));
    expect(screen.getByText('Identity')).toBeInTheDocument();
    expect(screen.getByDisplayValue('PX998877')).toBeInTheDocument();
    fireEvent.click(screen.getByText('Save Changes'));
    await waitFor(() => expect(mockGuestService.update).toHaveBeenCalled());
    const [, payload] = mockGuestService.update.mock.calls[0];
    expect(payload.id_number).toBe('PX998877');
    expect(payload.id_type).toBe('PASSPORT');
  });

  it('hides the ID everywhere and never sends it without guests.documents', async () => {
    await renderAs(['guests.view', 'guests.edit'], WITHOUT_ID);
    expect(screen.queryByText('ID Number')).not.toBeInTheDocument();
    expect(screen.getByPlaceholderText('Search by name, email or phone…')).toBeInTheDocument();

    // detail view: no Identity section (not an empty "—" that looks like a missing ID)
    fireEvent.click(screen.getByTitle('View'));
    expect(screen.queryByText('Identity')).not.toBeInTheDocument();
    expect(screen.queryByText('ID Type')).not.toBeInTheDocument();
    fireEvent.click(screen.getByText('Close'));

    // edit form: no ID inputs; saving does not send blank ID values
    fireEvent.click(screen.getByTitle('Edit'));
    expect(screen.queryByText('Identity')).not.toBeInTheDocument();
    expect(screen.queryByPlaceholderText('As on the document; empty if not shown')).not.toBeInTheDocument();
    fireEvent.click(screen.getByText('Save Changes'));
    await waitFor(() => expect(mockGuestService.update).toHaveBeenCalled());
    const [id, payload] = mockGuestService.update.mock.calls[0];
    expect(id).toBe(7);
    expect(payload.first_name).toBe('Ann');
    expect('id_type' in payload).toBe(false);
    expect('id_number' in payload).toBe(false);
  });

  it('a new guest created without guests.documents gets no generated ID number', async () => {
    await renderAs(['guests.view', 'guests.edit'], WITHOUT_ID);
    fireEvent.click(screen.getByText('New Guest'));
    const form = screen.getByText('Add New Guest').closest('div')!.parentElement!.parentElement!;
    expect(within(form).queryByText('Identity')).not.toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText('John'), { target: { value: 'Bob' } });
    fireEvent.change(screen.getByPlaceholderText('Doe'), { target: { value: 'Stone' } });
    fireEvent.change(screen.getByPlaceholderText('+255 712 345 678'), { target: { value: '0712000000' } });
    fireEvent.click(screen.getByText('Create Guest'));
    await waitFor(() => expect(mockGuestService.create).toHaveBeenCalled());
    const [payload] = mockGuestService.create.mock.calls[0];
    expect('id_type' in payload).toBe(false);
    expect('id_number' in payload).toBe(false);
  });
});
