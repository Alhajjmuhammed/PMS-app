import React from 'react';
import { AppState } from 'react-native';
import renderer, { act } from 'react-test-renderer';
import { MAX_WAIT_MS, MIN_GAP_MS, POLL_MS, useAutoRefresh } from '../useAutoRefresh';

let mockFocused = true;
jest.mock('@react-navigation/native', () => ({ useIsFocused: () => mockFocused }));

let appState: (state: string) => void;
let hook: ReturnType<typeof useAutoRefresh>;
const Screen = ({ refetches }: any) => { hook = useAutoRefresh(refetches); return null; };
const wait = (ms: number) => act(async () => { await jest.advanceTimersByTimeAsync(ms); });

describe('useAutoRefresh', () => {
  let tree: any;
  const remove = jest.fn();
  const show = async (refetches: any[]) => {
    await act(async () => { tree = renderer.create(<Screen refetches={refetches} />); });
    await wait(1);
  };
  const focus = async (on: boolean, refetches: any[]) => {
    mockFocused = on;
    await act(async () => { tree.update(<Screen refetches={refetches} />); });
  };
  beforeEach(() => {
    jest.useFakeTimers();
    mockFocused = true;
    jest.spyOn(AppState, 'addEventListener').mockImplementation(((_: string, cb: any) => { appState = cb; return { remove }; }) as any);
  });
  afterEach(() => {
    act(() => tree.unmount());
    jest.useRealTimers();
    jest.restoreAllMocks();
  });

  it('reads when shown (joining the first load), then every minute', async () => {
    const refetch = jest.fn().mockResolvedValue({});
    await show([refetch, false, undefined]);
    expect(refetch).toHaveBeenCalledTimes(1);
    expect(refetch).toHaveBeenCalledWith({ cancelRefetch: false });
    await wait(POLL_MS * 2);
    expect(refetch).toHaveBeenCalledTimes(3);
    expect(hook.refreshing).toBe(false);
  });

  it('asks nothing while another screen is in front, and reads on return', async () => {
    const refetch = jest.fn().mockResolvedValue({});
    await show([refetch]);
    await focus(false, [refetch]);
    await wait(POLL_MS * 5);
    expect(refetch).toHaveBeenCalledTimes(1);
    await focus(true, [refetch]);
    await wait(1);
    expect(refetch).toHaveBeenCalledTimes(2);
  });

  it('asks nothing while the app is in the background', async () => {
    const refetch = jest.fn().mockResolvedValue({});
    await show([refetch]);
    await act(async () => appState('background'));
    await wait(POLL_MS * 5);
    expect(refetch).toHaveBeenCalledTimes(1);
    await act(async () => appState('active'));
    await wait(1);
    expect(refetch).toHaveBeenCalledTimes(2);
  });

  it('switching quickly between screens is no request storm', async () => {
    const refetch = jest.fn().mockResolvedValue({});
    await show([refetch]);
    for (let i = 0; i < 10; i += 1) {
      await focus(false, [refetch]);
      await focus(true, [refetch]);
      await wait(10);
    }
    expect(refetch).toHaveBeenCalledTimes(1);
    await wait(MIN_GAP_MS);
    expect(refetch).toHaveBeenCalledTimes(2);
  });

  it('never has two rounds at the same time', async () => {
    let finish: (v: any) => void = () => undefined;
    const refetch = jest.fn(() => new Promise((resolve) => { finish = resolve; }));
    await show([refetch]);
    await wait(POLL_MS * 5);
    expect(refetch).toHaveBeenCalledTimes(1);
    await act(async () => finish({}));
    await wait(POLL_MS);
    expect(refetch).toHaveBeenCalledTimes(2);
  });

  it('asks less often while the server does not answer', async () => {
    const refetch = jest.fn().mockResolvedValue({ isError: true });
    await show([refetch]);
    await wait(POLL_MS);
    expect(refetch).toHaveBeenCalledTimes(1);
    await wait(POLL_MS);
    expect(refetch).toHaveBeenCalledTimes(2);
    await wait(MAX_WAIT_MS * 6);
    expect(refetch.mock.calls.length).toBeLessThan(11);
  });

  it('pulling down shows the spinner until the answer is there', async () => {
    let finish: (v: any) => void = () => undefined;
    const refetch = jest.fn().mockResolvedValueOnce({}).mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    await show([refetch]);
    act(() => { hook.onRefresh(); });
    expect(hook.refreshing).toBe(true);
    await wait(1);
    expect(refetch).toHaveBeenCalledTimes(2);
    await act(async () => finish({}));
    await wait(1);
    expect(hook.refreshing).toBe(false);
  });
});
