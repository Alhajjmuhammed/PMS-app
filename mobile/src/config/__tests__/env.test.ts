import { releaseAddressError } from '../apiAddress';

const load = (address: string | undefined, dev: boolean) => {
  const g = globalThis as any;
  const before = g.__DEV__;
  g.__DEV__ = dev;
  if (address === undefined) delete process.env.EXPO_PUBLIC_API_BASE_URL;
  else process.env.EXPO_PUBLIC_API_BASE_URL = address;
  let env: any;
  jest.isolateModules(() => { env = require('../env'); });
  g.__DEV__ = before;
  delete process.env.EXPO_PUBLIC_API_BASE_URL;
  return env;
};
const LIVE = 'https://pmsapi.easyfixsoft.com';

describe('the server a build talks to', () => {
  it('an ordinary release build uses the live server', () => {
    for (const none of [undefined, '', '  ']) {
      expect(load(none, false)).toMatchObject({ API_BASE_URL: LIVE, ADDRESS_ERROR: null });
    }
    expect(load('https://pms.hotel.test/', false)).toMatchObject({ API_URL: 'https://pms.hotel.test/api/v1', ADDRESS_ERROR: null });
  });

  it.each(['http://192.168.1.20:8000', 'pmsapi.hotel.test', 'https://', 'htps://pms.hotel.test', 'https:/pms.hotel.test'])(
    'a release build with the wrong address %s says so and never uses the live server', (address) => {
      const env = load(address, false);
      expect(env.ADDRESS_ERROR).toContain(address);
      expect(env.API_BASE_URL).not.toBe(LIVE);
      expect(releaseAddressError(address)).toBe(env.ADDRESS_ERROR);
    });

  it('a development build may use http', () => {
    expect(load('http://192.168.1.20:8000', true)).toMatchObject({ API_BASE_URL: 'http://192.168.1.20:8000', ADDRESS_ERROR: null });
  });
});
