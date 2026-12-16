import { describeLog } from '../auditText';
import { setLanguage, tServer } from '../i18n';
import { roomChoiceLabel } from '../roomChoices';

afterEach(() => setLanguage('en'));

it('the audit log has no codes and is in the user\'s language', () => {
  expect(describeLog('Account a@b.test created (FRONT_DESK)')).toBe('Account a@b.test created (Front Desk)');
  expect(describeLog('Plan of Kibo: not chosen -> all_in_one')).toBe('Plan of Kibo: not chosen -> All in one (hotel and restaurant)');
  setLanguage('sw');
  expect(describeLog('a@b.test signed in')).toBe('a@b.test ameingia');
  expect(describeLog('Payroll: allowance for Asha Juma added')).toBe('Mishahara: posho kwa Asha Juma, imeongezwa');
  expect(describeLog('Payroll: pay run October 2026 marked as paid')).toBe('Mishahara: malipo ya Oktoba 2026 yamewekwa kuwa yamelipwa');
  expect(describeLog('Charges to rooms changed: enabled, stay_limit')).toBe('Gharama za vyumba zimebadilishwa: kuwasha au kuzima, kikomo kwa ukaaji mmoja');
  expect(describeLog('Folio F-1: TZS 5,000 of payment PAY-1 refunded by Cash: too much')).toBe('Folio F-1: TZS 5,000 ya malipo PAY-1 imerudishwa kwa Fedha taslimu: too much');
});

it('a floor with a name is not called "Floor First Floor"', () => {
  expect(roomChoiceLabel({ id: 1, room_number: '101', floor: 'First Floor', room_type: 'Standard' } as any)).toBe('101 · First Floor · Standard');
  expect(roomChoiceLabel({ id: 1, room_number: '101', floor: '1', room_type: 'Standard' } as any)).toBe('101 · Floor 1 · Standard');
});

describe('texts the server has written', () => {
  afterEach(() => setLanguage('en'));
  it('dates and the cleaning after a check-out are read in Swahili too', () => {
    setLanguage('sw');
    expect(tServer('KIBO1: 30 Dec 2026 - 03 Aug 2027, Standard.')).toBe('KIBO1: 30 Des 2026 - 03 Ago 2027, Standard.');
    expect(tServer('Post-checkout cleaning — Asha Juma checked out')).toBe('Usafi baada ya mgeni kuondoka — Asha Juma');
  });
});
