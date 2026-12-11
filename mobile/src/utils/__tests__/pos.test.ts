import { buildOrderLines } from '../pos';

describe('buildOrderLines', () => {
  it('builds lines for the single-call create (menu_item / quantity)', () => {
    expect(buildOrderLines([
      { product: { id: 1 }, quantity: 2 },
      { product: { id: 2 }, quantity: 1 },
    ])).toEqual([{ menu_item: 1, quantity: 2 }, { menu_item: 2, quantity: 1 }]);
  });

  it('merges duplicates and drops non-positive quantities', () => {
    expect(buildOrderLines([
      { product: { id: 1 }, quantity: 1 },
      { product: { id: 1 }, quantity: 2 },
      { product: { id: 3 }, quantity: 0 },
    ])).toEqual([{ menu_item: 1, quantity: 3 }]);
  });
});
