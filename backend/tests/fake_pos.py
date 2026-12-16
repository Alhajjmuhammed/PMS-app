"""
A small restaurant POS for tests: Python standard library only, no Django, nothing from the
PMS itself, so that it checks the wire format (contract v1) from the outside.

    pos = FakePos(send=...)            # send(method, path, headers, body) -> (status, bytes)
    with pos:                          # answers the PMS on http://127.0.0.1:<port>/hotel-link/v1/
        pos.connect(code)
        stay = pos.rooms('205')[1]['stays'][0]
        status, answer = pos.charge(stay, '15000.00', order='ORD-1')

By hand, next to a running PMS (with EASYFIX_LINK_ALLOW_LOCAL=True):
    python tests/fake_pos.py --port 8350 EFPMS1.xxxx
"""
import argparse
import base64
import hashlib
import hmac
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_PATH = '/hotel-link/v1/'


def signature(key, stamp, method, path, body):
    return hmac.new(key.encode(), f'{stamp}.{method}.{path}.'.encode() + body, hashlib.sha256).hexdigest()


def send_over_http(origin):
    def send(method, path, headers, body):
        request = urllib.request.Request(origin + path, data=body or None, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=20) as answer:
                return answer.status, answer.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()
    return send


class FakePos:
    def __init__(self, send=None, name='The Grill', currency='TZS', port=0):
        self.send = send
        self.name, self.currency = name, currency
        self.pms_path = self.link_id = self.key = ''
        self.charges = {}        # key -> row as its own charges list shows it
        self.open_bills = {}     # stay -> {'orders': [...], 'pending': [...]}
        self.closed = []         # stays the PMS told us have ended
        self.calls = []          # (method, path) of every call with a good signature
        self.enabled = True
        self.why = None          # why it is off (None: an older POS that does not say)
        self.told = []           # what the PMS said about its own side ('changed/')
        self.no_changed = False  # an older POS that cannot be told
        self.clock = 0           # its clock is wrong by so many seconds
        self.down = False        # every call of the PMS gets a 503
        self.slow = 0            # seconds before every answer
        self.no_list = False     # an older POS without the charges list
        self.page_size = 500
        self.orders = {}         # charge key -> copy of its order, for an older charge (contract §12)
        pos = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def date_time_string(self, timestamp=None):
                return super().date_time_string(time.time() + pos.clock)

            def _answer(self, status, data):
                raw = json.dumps(data).encode()
                try:
                    self.send_response(status)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    pass   # the caller did not wait

            def _handle(self):
                body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
                if pos.slow:
                    time.sleep(pos.slow)
                if pos.down:
                    return self._answer(503, {'error': 'down'})
                stamp = self.headers.get('X-Easyfix-Timestamp', '')
                good = signature(pos.key, stamp, self.command, self.path, body)
                if (self.headers.get('X-Easyfix-Link') != pos.link_id or not stamp.isdigit()
                        or abs(time.time() + pos.clock - int(stamp)) > 300
                        or not hmac.compare_digest(good, self.headers.get('X-Easyfix-Signature', ''))):
                    return self._answer(401, {'error': 'Not signed correctly.', 'code': 'UNAUTHORIZED'})
                pos.calls.append((self.command, self.path))
                self._answer(*pos.handle(self.command, self.path, body))

            do_GET = do_POST = _handle

        self.server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
        self.server.daemon_threads = True
        self.base_url = f'http://127.0.0.1:{self.server.server_port}{BASE_PATH}'

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .05}, daemon=True).start()
        return self

    def __exit__(self, *_exc):
        self.server.shutdown()
        self.server.server_close()

    # ── what the PMS asks ────────────────────────────────────────────────────

    def handle(self, method, target, body):
        parts = urllib.parse.urlsplit(target)
        query = dict(urllib.parse.parse_qsl(parts.query))
        what = (method, parts.path.removeprefix(BASE_PATH))
        if what == ('GET', 'ping/'):
            return 200, {'ok': True, 'enabled': self.enabled, 'name': self.name, 'currency': self.currency,
                         **({'why': self.why} if self.why and not self.enabled else {})}
        if what == ('POST', 'changed/') and not self.no_changed:
            self.told.append(json.loads(body))
            return 200, {'ok': True}
        if what == ('GET', 'open-bills/'):
            return 200, self.open_bills.get(query.get('stay'), {'orders': [], 'pending': []})
        if what == ('POST', 'stay-closed/'):
            self.closed.append(json.loads(body)['stay'])
            return 200, {'ok': True}
        if what == ('GET', 'charges/') and not self.no_list:
            rows = [r for r in sorted(self.charges.values(), key=lambda r: r['at'])
                    if query['from'] <= r['at'][:10] <= query['to']]
            page = int(query.get('page', 1))
            more = len(rows) > page * self.page_size
            return 200, {'charges': rows[(page - 1) * self.page_size:page * self.page_size],
                         'next_page': page + 1 if more else None}
        key = what[1].removeprefix('charges/').removesuffix('/order/')
        if method == 'GET' and key in self.orders:
            return 200, {'order': self.orders[key]}
        return 404, {'error': 'Not found.'}

    # ── what it asks the PMS ─────────────────────────────────────────────────

    def call(self, method, path, body=None, *, stamp=None, key=None, headers=None, link_id=None, raw=None,
             signed_path=None, signed_body=None):
        """(status, answer). The extra arguments make a call that is wrong on purpose."""
        target = self.pms_path + path
        sent = raw if raw is not None else b'' if body is None else json.dumps(body).encode()
        stamp = str(int(time.time())) if stamp is None else str(stamp)
        head = {
            'X-Easyfix-Link': self.link_id if link_id is None else link_id, 'X-Easyfix-Timestamp': stamp,
            'X-Easyfix-Signature': signature(key or self.key, stamp, method, signed_path or target,
                                             sent if signed_body is None else signed_body),
            'Content-Type': 'application/json', **(headers or {})}
        status, answer = self.send(method, target, head, sent)
        return status, json.loads(answer or b'{}')

    def read_code(self, code):
        assert code.startswith('EFPMS1.')
        inside = json.loads(base64.urlsafe_b64decode(code[7:] + '=' * (-len(code[7:]) % 4)))
        return inside['u'], inside['l'], inside['k']

    def connect(self, code, **changes):
        address, self.link_id, self.key = self.read_code(code)
        assert address.endswith('/')
        self.pms_path = urllib.parse.urlsplit(address).path
        if self.send is None:
            self.send = send_over_http(address[:-len(self.pms_path)])
        return self.connect_again(**changes)

    def connect_again(self, **changes):
        return self.call('POST', 'connect/', {
            'base_url': self.base_url, 'name': self.name, 'currency': self.currency,
            'timezone': 'Africa/Dar_es_Salaam', **changes})

    def ping(self):
        return self.call('GET', 'ping/')

    def rooms(self, number):
        return self.call('GET', f'rooms/?q={urllib.parse.quote(number)}')

    def quote(self, *amounts, order='', currency=None):
        query = [('currency', currency or self.currency), *(('amount', a) for a in amounts)]
        return self.call('GET', 'quote/?' + urllib.parse.urlencode([*query, ('order_ref', order and f'ref-{order}')]))

    def charge(self, stay, amount, /, *, order='ORD-1', key=None, keep=True, shown=True, **changes):
        """
        ``stay``: one entry of rooms(). Sent again with the same ``key``: the same charge.
        ``shown``: (amount, currency) the cashier said yes to; True: what the hotel says now; None: an older POS.
        """
        if shown is True:
            found = self.quote(amount, order=order)[1]
            shown = (found['quotes'][0]['amount_posted'], found['currency_posted']) if 'quotes' in found else None
        if shown:
            changes = {'expect_posted': shown[0], 'expect_currency': shown[1], **changes}
        key = key or str(uuid.uuid4())
        body = {
            'key': key, 'stay': stay['stay'], 'room': stay['room'], 'amount': amount, 'net': amount, 'tax': '0.00',
            'currency': self.currency, 'order_number': order, 'order_ref': f'ref-{order}',
            'description': f'Restaurant: order {order}', 'outlet': self.name, 'cashier': 'Neema',
            'at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'lines': [{'name': 'Pilau', 'qty': '1', 'amount': amount}], **changes}
        status, answer = self.call('POST', 'charges/', body, headers={'Idempotency-Key': key})
        if keep:
            self.charges[key] = {
                'key': key, 'order_number': body['order_number'], 'amount': body['amount'],
                'currency': body['currency'], 'state': 'posted' if status in (200, 201) else 'pending',
                'at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
            if status == 409:
                del self.charges[key]   # refused: not in the list
        self.last_key = key
        return status, answer

    def get(self, key):
        return self.call('GET', f'charges/{key}/')

    def reverse(self, key, reason='Wrong room', by='Neema'):
        status, answer = self.call('POST', f'charges/{key}/reverse/', {'reason': reason, 'by': by})
        if status == 200 and key in self.charges:
            self.charges[key]['state'] = 'reversed'
        return status, answer


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('code', help='the one-time code of the PMS')
    parser.add_argument('--port', type=int, default=8350)
    parser.add_argument('--currency', default='TZS')
    parser.add_argument('--charge', nargs=2, metavar=('ROOM', 'AMOUNT'), action='append', default=[])
    parser.add_argument('--open', metavar='ROOM', action='append', default=[], help='leave an open order for this room')
    args = parser.parse_args()
    with FakePos(currency=args.currency, port=args.port) as pos:
        print('connect', pos.connect(args.code), flush=True)
        while (args.charge or args.open) and not pos.ping()[1].get('enabled'):
            print('waiting until the hotel switches room charges on', flush=True)
            time.sleep(5)
        for number, (room, amount) in enumerate(args.charge, 1):
            found = pos.rooms(room)
            print('rooms', found, flush=True)
            if found[0] == 200 and found[1]['stays']:
                print('charge', pos.charge(found[1]['stays'][0], amount, order=f'ORD-{number}'), flush=True)
        for room in args.open:
            found = pos.rooms(room)
            if found[0] == 200 and found[1]['stays']:
                pos.open_bills[found[1]['stays'][0]['stay']] = {
                    'orders': [{'number': 'ORD-99', 'total': '12000.00', 'status': 'open'}], 'pending': []}
        print(f'answering on {pos.base_url}; Ctrl+C to stop', flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
