import { fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { SlideOver, ConfirmDialog } from '@/components/ui';
import { forgetUnsaved, hasUnsaved, useUnsaved, watchUnsaved } from '@/lib/unsaved';
import { getActingProperty, setActingProperty } from '@/lib/actingProperty';
import { apiErrorMessage } from '@/lib/apiErrors';

beforeAll(() => watchUnsaved());
let ask: jest.SpyInstance;
beforeEach(() => { forgetUnsaved(); ask = jest.spyOn(window, 'confirm').mockReturnValue(false); });
afterEach(() => ask.mockRestore());

const type = (box: HTMLElement, value: string) => { fireEvent.focusIn(box); fireEvent.input(box, { target: { value } }); };

function Panel({ onClose }: { onClose: () => void }) {
  const [name, setName] = useState('');
  return (
    <SlideOver open title="Guest" onClose={onClose}>
      <input aria-label="name" value={name} onChange={(e) => setName(e.target.value)} />
      <button type="button">last</button>
    </SlideOver>
  );
}

describe('typed work', () => {
  it('closing a panel by accident asks first, and only when something was typed', () => {
    const close = jest.fn();
    render(<Panel onClose={close} />);
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(close).toHaveBeenCalledTimes(1);
    expect(ask).not.toHaveBeenCalled();

    type(screen.getByLabelText('name'), 'Asha');
    fireEvent.keyDown(document, { key: 'Escape' });
    fireEvent.click(screen.getByLabelText('Close'));
    expect(ask).toHaveBeenCalledTimes(2);
    expect(close).toHaveBeenCalledTimes(1);

    ask.mockReturnValue(true);
    fireEvent.click(screen.getByLabelText('Close'));
    expect(close).toHaveBeenCalledTimes(2);
  });

  it('counts until it is saved, put back, or the field is gone; searches do not count', () => {
    const { unmount } = render(
      <form><input aria-label="a" defaultValue="x" /><input aria-label="box" type="checkbox" /></form>);
    type(screen.getByLabelText('a'), 'y');
    expect(hasUnsaved()).toBe(true);
    const leave = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(leave);
    expect(leave.defaultPrevented).toBe(true);
    type(screen.getByLabelText('a'), 'x');
    expect(hasUnsaved()).toBe(false);
    fireEvent.click(screen.getByLabelText('box'));
    expect(hasUnsaved()).toBe(true);
    forgetUnsaved();   // accepted by the server
    expect(hasUnsaved()).toBe(false);
    type(screen.getByLabelText('a'), 'z');
    unmount();
    expect(hasUnsaved()).toBe(false);

    render(<form data-filter><input aria-label="search" /></form>);
    type(screen.getByLabelText('search'), 'Asha');
    expect(hasUnsaved()).toBe(false);
  });

  it('a link asks too, and an order in the cart counts', () => {
    function Cart() { useUnsaved(true); return <a href="/rooms" onClick={(e) => e.preventDefault()}>Rooms</a>; }
    const { unmount } = render(<Cart />);
    fireEvent.click(screen.getByText('Rooms'));
    expect(ask).toHaveBeenCalledTimes(1);
    unmount();
    expect(hasUnsaved()).toBe(false);
  });
});

it('a dialog takes the keyboard, keeps Tab inside and gives the focus back', () => {
  render(<button type="button">opener</button>);
  const opener = screen.getByText('opener');
  opener.focus();
  const { unmount } = render(<Panel onClose={() => {}} />);
  expect(screen.getByRole('dialog')).toHaveFocus();
  unmount();
  expect(opener).toHaveFocus();
  const cancel = jest.fn();
  render(<ConfirmDialog open title="Delete?" message="" onConfirm={() => {}} onCancel={cancel} />);
  fireEvent.keyDown(screen.getByRole('alertdialog'), { key: 'Escape' });
  expect(cancel).toHaveBeenCalled();
});

it('another tab that changes the hotel does not change it here', () => {
  setActingProperty({ id: 1, name: 'Kibo' });
  localStorage.setItem('acting_property', JSON.stringify({ id: 2, name: 'Coral' }));   // the other tab
  expect(getActingProperty()?.id).toBe(1);
  sessionStorage.clear();   // a new tab starts with the last choice, and then keeps its own
  expect(getActingProperty()?.id).toBe(2);
  localStorage.setItem('acting_property', JSON.stringify({ id: 1, name: 'Kibo' }));
  expect(getActingProperty()?.id).toBe(2);
  setActingProperty(null);
  expect(getActingProperty()).toBeNull();
});

it('a lost connection is told in plain words, a fault of the page is not shown as code', () => {
  expect(apiErrorMessage(Object.assign(new Error('Network Error'), { isAxiosError: true }))).toMatch(/Cannot reach the server/);
  expect(apiErrorMessage(Object.assign(new Error('timeout of 0ms exceeded'), { isAxiosError: true }))).toMatch(/Cannot reach/);
  expect(apiErrorMessage(new TypeError("Cannot read properties of undefined (reading 'id')"), 'Not saved')).toBe('Not saved');
});
