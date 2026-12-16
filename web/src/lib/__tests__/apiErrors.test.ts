import { apiErrorMessage } from '../apiErrors';

const refused = (data: unknown) => apiErrorMessage({ response: { status: 400, data } }, 'Not saved.');

describe('apiErrorMessage', () => {
  it('names the field that was refused', () => {
    expect(refused({ amount: ['Too much.'] })).toBe('amount: Too much.');
  });
  it('also inside a part of the form: a new guest, the second room', () => {
    expect(refused({ guest: { last_name: ['Last name contains invalid characters.'] } })).toBe('last name: Last name contains invalid characters.');
    expect(refused({ rooms: [{}, { adults: ['Too many.'] }] })).toBe('adults: Too many.');
    expect(refused({ rooms: [{ non_field_errors: ['Choose one.'] }] })).toBe('Choose one.');
  });
  it('does not show the name of a table', () => {
    expect(refused({ detail: 'No GroupBooking matches the given query.' })).toBe('Not saved.');
  });
  it('a refusal without a text says what was not done', () => {
    expect(refused({ guest: {}, rooms: [{}], ok: false })).toBe('Not saved.');
  });
});
