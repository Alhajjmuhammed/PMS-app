/** CSV files: complete, readable in Excel, and no text that runs as a formula. */
import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import api from '../api';
import { toCsv } from '../csv';
import ExportCenterPage from '../../app/reports/export/page';

jest.mock('next/navigation', () => ({ useRouter: () => ({ push: jest.fn() }) }));
jest.mock('../../contexts/AuthContext', () => ({ useAuth: () => ({ can: () => true }) }));
jest.mock('../../components/Layout', () => ({ __esModule: true, default: ({ children }: any) => <div>{children}</div> }));

it('doubles quotes and keeps commas and line breaks inside the cell', () => {
  expect(toCsv(['Name', 'Note'], [['Ng\'wana "Bibi", Dar', 'line 1\nline 2'], [null, 0]]))
    .toBe('"Name","Note"\r\n"Ng\'wana ""Bibi"", Dar","line 1\nline 2"\r\n"","0"');
});

it('text that a spreadsheet would run is made plain text, numbers stay numbers', () => {
  expect(toCsv(['a'], [['=1+1'], ['+cmd|x'], ['-2+3'], ['@SUM(A1)'], ['\t=1'], ['-50000.00'], ['+255712345678']]))
    .toBe(['"a"', '"\'=1+1"', '"\'+cmd|x"', '"\'-2+3"', '"\'@SUM(A1)"', '"\'\t=1"', '"-50000.00"', '"+255712345678"'].join('\r\n'));
});

describe('Export Center, reservations', () => {
  let files: { name: string; parts: string[] }[];
  const realCreate = URL.createObjectURL;
  beforeEach(() => {
    files = [];
    const RealBlob = global.Blob;
    jest.spyOn(global, 'Blob').mockImplementation(((parts: string[], o: any) => {
      files.push({ name: '', parts });
      return new RealBlob(parts, o);
    }) as any);
    URL.createObjectURL = jest.fn(() => 'blob:x');
    URL.revokeObjectURL = jest.fn();
    jest.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      files[files.length - 1].name = this.download;
    });
  });
  afterEach(() => { jest.restoreAllMocks(); URL.createObjectURL = realCreate; });

  const exportReservations = async () => {
    render(<ExportCenterPage />);
    const buttons = screen.getAllByRole('button', { name: 'Export' });
    await act(async () => { fireEvent.click(buttons[buttons.length - 1]); });
  };

  const row = (n: number) => ({
    id: n, confirmation_number: `KIGA${n}`, guest: { first_name: '=HYPERLINK("x")', last_name: `G${n}`, email: 'a@b.c', phone: '+255700' },
    rooms: [{ room_type_name: 'Suite', room_number: null, nightly_rates: [{ date: '2026-12-15', rate: '1' }] }],
    assigned_room_number: '401', check_in_date: '2026-12-14', check_out_date: '2026-12-16', nights: 2, adults: 2, children: 0,
    status: 'CHECKED_IN', source: 'WALK_IN', channel_name: null, external_id: '', total_amount: '640000.00',
    special_requests: 'a "quiet" room\nplease', created_at: '2026-12-15T20:00:00Z',
  });

  it('has every reservation of the period with flat columns and a byte order mark', async () => {
    // 2 pages of the server: api.get has to ask for both
    const http = jest.spyOn((api as any).client, 'get').mockImplementation((async (_url: string, config: any) => (
      config.params.page === 2
        ? { data: { count: 51, next: null, results: [{ ...row(51), booking: { id: 1, code: 'MWB-7TPR8Z', rooms: 2 } }] } }
        : { data: { count: 51, next: 'http://x/?page=2', results: Array.from({ length: 50 }, (_, i) => row(i + 1)) } }
    )) as any);
    await exportReservations();
    expect(http).toHaveBeenCalledTimes(2);
    // the stay touches the period, also when it began before it
    expect(Object.keys((http.mock.calls[0][1] as any).params)).toEqual(expect.arrayContaining(['check_in_date__gte', 'check_out_date__lte']));
    const [bom, csv] = files[0].parts;
    expect(bom).toBe('﻿');
    expect(files[0].name).toMatch(/^reservations-.*\.csv$/);
    expect(csv.match(/"KIGA\d+"/g)).toHaveLength(51);
    expect(csv).toContain('"KIGA51","MWB-7TPR8Z","\'=HYPERLINK(""x"") G51","+255700"');
    expect(csv).toContain('"a ""quiet"" room\nplease"');
    expect(csv).not.toContain('{');
  });

  it('says so instead of saving an empty file', async () => {
    jest.spyOn((api as any).client, 'get').mockResolvedValue({ data: { count: 0, next: null, results: [] } });
    await exportReservations();
    expect(files).toHaveLength(0);
    expect(screen.getByText('Nothing to export for these dates')).toBeTruthy();
  });
});
