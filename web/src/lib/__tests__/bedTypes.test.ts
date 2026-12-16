import { bedChoices, bedText } from '../bedTypes';

it('a bed typed by hand is shown as it is and stays chosen in the edit form', () => {
  expect(bedText('King + 2 Single')).toBe('King + 2 Single');
  expect(bedText('double')).toBe('Double');
  expect(bedText('')).toBe('—');
  expect(bedChoices('King + 2 Single')[0]).toBe('King + 2 Single');
  expect(bedChoices('King').filter((b) => b.toLowerCase() === 'king')).toEqual(['King']);
});
