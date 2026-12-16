"""
The hotel's taxes on one charge, for the bill (FolioCharge.save) and the quote (PricingService.room_tax).

Three kinds of TaxConfiguration:
  a percentage              VAT, hotel levy: on the price of the charge
  an amount per charge      a levy per room and night
  an amount per person      infrastructure tax in Zanzibar: guests x amount for each night of a
                            room, often in US dollars. Never worked out on other charges, and a
                            discount does not lower it: it does not depend on the price.

Rounding: the percentages and amounts per charge are added up and rounded once, half up, to the
cent, as always. The tax per person is guests x amount, changed into the hotel's currency and
rounded half up to what can be paid in it (whole shillings).

What a tax consisted of is written on the charge (FolioCharge.tax_parts) when the hotel's place
is chosen or a tax per person is on it. The bill then shows each tax by the name and rate it was
charged with, whatever is changed in the settings later. A part:
  {tax, name, rate, amount}                                       rate None: an amount
  {..., persons, children, each, currency, fx, fx_rate, fx_unit}  per person; fx '' without conversion
"""
from collections import OrderedDict
from decimal import ROUND_HALF_UP, Decimal

from apps.core.business_date import property_today
from apps.core.money import property_currency

from .exchange import convert, current_rate, rate_text
from .models import ExchangeRate

ZERO = Decimal('0')
CENT = Decimal('0.01')


def number(value):
    """18.00 -> '18', 2.50 -> '2.5'"""
    text = f'{Decimal(value):f}'
    return text.rstrip('0').rstrip('.') if '.' in text else text


def cents(value):
    return Decimal(value).quantize(CENT, ROUND_HALF_UP)


def conversion(tax, prop):
    """
    (rate, currency of the 1, text) from the tax's currency to the hotel's; (None, '', '') when it
    is the same; None when no rate is known. The rate typed for this tax wins, then the hotel's
    exchange rate, then the last one it had.
    """
    base = property_currency(prop)
    if not tax.currency or tax.currency == base:
        return None, '', ''
    if tax.own_rate:
        return tax.own_rate, tax.currency, rate_text(tax.own_rate, tax.currency, base)
    rate = current_rate(prop)
    if rate is None or rate.second_currency != tax.currency:
        rate = ExchangeRate.objects.filter(
            property=prop, base_currency=base, second_currency=tax.currency).order_by('-pk').first()
    return rate and (rate.rate, rate.unit_currency, str(rate))


class TaxTable:
    """The active taxes of a hotel for room charges or for everything else."""

    def __init__(self, prop, is_room):
        from apps.properties.models import TaxConfiguration
        self.prop = prop
        wanted = {'applies_to_room': True} if is_room else {'applies_to_services': True}
        taxes = list(TaxConfiguration.objects.filter(property=prop, is_active=True, **wanted).order_by('pk'))
        self.plain = [t for t in taxes if not t.per_person]
        self.per_person = [t for t in taxes if t.per_person] if is_room else []
        self._rates = {}

    def person_part(self, tax, guests):
        """``guests``: (adults, children). None without anybody or without an exchange rate."""
        adults, children = guests
        persons = adults + (children if tax.count_children else 0)
        if tax.pk not in self._rates:
            self._rates[tax.pk] = conversion(tax, self.prop)
        how = self._rates[tax.pk]
        if not persons or how is None:
            return None
        base = property_currency(self.prop)
        part = {'tax': tax.pk, 'name': tax.name, 'rate': None, 'persons': persons, 'children': tax.count_children,
                'each': number(tax.rate), 'currency': tax.currency or base, 'fx': how[2],
                'fx_rate': f'{how[0]:f}' if how[0] else '', 'fx_unit': how[1]}
        return {**part, 'amount': str(person_amount(part, persons, base))}

    def work_out(self, amount, guests=None, keep=()):
        """
        (tax, parts) of a charge of ``amount``. ``guests``: whom a room night is for.
        ``keep``: parts per person it already has, which stay.
        """
        exact = [amount * t.rate / 100 if t.is_percentage else t.rate for t in self.plain]
        total = cents(sum(exact, ZERO))
        parts = [{'tax': t.pk, 'name': t.name, 'rate': number(t.rate) if t.is_percentage else None, 'amount': cents(x)}
                 for t, x in zip(self.plain, exact)]
        if parts:
            parts[-1]['amount'] = total - sum((p['amount'] for p in parts[:-1]), ZERO)
        parts = [{**p, 'amount': str(p['amount'])} for p in parts]
        people = list(keep) or [p for t in self.per_person if guests and (p := self.person_part(t, guests))]
        return total + person_tax(people), parts + people


def person_amount(part, persons, base):
    """persons x each in the hotel's currency ``base``, at the exchange rate of the part."""
    rate, unit = (Decimal(part['fx_rate']), part['fx_unit']) if part['fx_rate'] else (Decimal('1'), base)
    return cents(convert(persons * Decimal(part['each']), rate, unit, base))


def person_tax(parts):
    """The tax per person in these parts."""
    return sum((Decimal(p['amount']) for p in parts or () if 'persons' in p), ZERO)


def opposite(parts):
    """The parts of the line that takes a charge back."""
    return [{**p, 'amount': str(-Decimal(p['amount'])), **({'persons': -p['persons']} if 'persons' in p else {})}
            for p in parts]


def part_of(all_parts, share, total):
    """
    The parts of a discount: ``share`` of every tax on the price, adding up to ``total``.
    ``all_parts``: tax_parts of the charges it is on; [] when one of them has none.
    """
    if not total or not all(all_parts):
        return []
    rows = OrderedDict()
    for p in (p for parts in all_parts for p in parts if 'persons' not in p):
        row = rows.setdefault((p['tax'], p['name'], p['rate']), {**p, 'amount': ZERO})
        row['amount'] += Decimal(p['amount'])
    out = [{**row, 'amount': cents(row['amount'] * share)} for row in rows.values()]
    if not out:
        return []
    out[-1]['amount'] = total - sum((p['amount'] for p in out[:-1]), ZERO)
    return [{**p, 'amount': str(p['amount'])} for p in out]


# ── who sleeps in a room ──────────────────────────────────────────────────────

def _spread(wanted, total):
    """What each room has, made to add up to the booking's number of guests."""
    out, left = [], total
    for n in wanted:
        out.append(min(n, left))
        left -= out[-1]
    if out:
        out[0] += left
    return out


def guests_of(line):
    """
    (adults, children) in one booked room. The number on the booking is the true one, because the
    desk changes it there; with several rooms each has its own share, and together never more or
    less than the booking.
    """
    booking = line.reservation
    lines = sorted(booking.rooms.all(), key=lambda x: x.pk)
    adults = _spread([x.adults for x in lines], booking.adults)
    children = _spread([x.children for x in lines], booking.children)
    return next(((a, c) for x, a, c in zip(lines, adults, children) if x.pk == line.pk), (booking.adults, booking.children))


def follow_guests(reservation, first_night, user=None):
    """
    The number of guests of a stay was changed: the tax per person of the nights from
    ``first_night`` on that are already on the bill follows, with a line of its own for every
    night. The nights to come are charged with the new number anyway. Returns the lines.
    """
    from .models import Folio, FolioCharge
    from .payments import _after_change, lock_folio
    from .services import ROOM_NIGHT_REF_PREFIX
    folio = Folio.objects.filter(reservation=reservation).first()
    if folio is None:
        return []
    lock_folio(folio)
    if folio.status == Folio.Status.CLOSED:
        return []
    lines, base, today = [], property_currency(reservation.hotel), property_today(reservation.hotel)
    for room in reservation.rooms.select_related('room', 'room_type'):
        adults, children = guests_of(room)
        marker = f'{ROOM_NIGHT_REF_PREFIX}:{room.pk}:'
        nights = FolioCharge.objects.filter(
            folio=folio, reference__startswith=marker, charge_date__gte=first_night, voided_by_line=None, void_of=None)
        for charge in nights.select_related('charge_code').order_by('charge_date'):
            reference = f'GUESTS:{charge.pk}'
            earlier = FolioCharge.objects.filter(folio=folio, reference=reference, voided_by_line=None, void_of=None)
            parts = []
            for p in (p for p in charge.tax_parts if 'persons' in p):
                mine = [p] + [x for e in earlier for x in e.tax_parts if x['tax'] == p['tax']]
                counted, tax = sum(x['persons'] for x in mine), sum((Decimal(x['amount']) for x in mine), ZERO)
                persons = adults + (children if p['children'] else 0)
                if persons != counted:   # at the amount and the exchange rate the night was charged with
                    parts.append({**p, 'persons': persons - counted, 'amount': str(person_amount(p, persons, base) - tax)})
                    old, new = counted, persons
            if not parts:
                continue
            where = room.room.room_number if room.room_id else room.room_type.name
            line = FolioCharge(
                folio=folio, charge_code=charge.charge_code, quantity=1, unit_price=ZERO, reference=reference,
                description=f'Guests {new} instead of {old}: {charge.charge_date} - Room {where}',
                charge_date=today, posted_by=user, tax_amount=person_tax(parts), tax_parts=parts)
            line.save(keep_tax_amount=True)
            lines.append(line)
    if lines:
        folio.refresh_from_db()
        _after_change(folio, user)
    return lines

