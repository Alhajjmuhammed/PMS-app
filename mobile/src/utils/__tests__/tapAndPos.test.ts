import { tapTarget } from '../notificationLinks';
import { cartCount, posLayout } from '../pos';

describe('a tapped notification', () => {
  const all = () => true;
  const list = { tab: 'Notifications', screen: 'NotificationList' };
  it('opens the record, as the server answers for the signed-in person', () => {
    expect(tapTarget({ id: 3, link: '/reservations/99' }, { id: 3, link: '/housekeeping/4' }, all))
      .toEqual({ tab: 'Housekeeping', screen: 'HousekeepingTask', params: { taskId: 4 } });
  });
  it('was for somebody else who used this phone: only the own list', () => {
    expect(tapTarget({ id: 3, link: '/reservations/99' }, null, all)).toEqual(list);
  });
  it('without an answer the link of the phone counts', () => {
    expect(tapTarget({ id: 3, link: '/maintenance/7' }, undefined, all).screen).toBe('MaintenanceRequest');
    expect(tapTarget({ id: null, link: 'https://x.test/evil/1' }, undefined, all)).toEqual(list);
  });
  it('never opens a screen the person may not open', () => {
    const own = { id: 3, link: '/reservations/1' };
    expect(tapTarget({ id: 3, link: null }, own, (s) => s !== 'ReservationDetail'))
      .toEqual({ tab: 'Notifications', screen: 'NotificationDetail', params: { id: 3 } });
  });
});

describe('order screen', () => {
  it.each([[320, 1, false], [360, 1, false], [412, 1, false], [600, 2, false], [800, 2, false], [1024, 2, true], [1280, 3, true]])(
    '%i wide: %i per row', (width, columns, sideCart) => {
      expect(posLayout(width)).toEqual({ columns, sideCart });
    });
  it('counts pieces', () => expect(cartCount([{ quantity: 2 }, { quantity: 1 }])).toBe(3));
});
