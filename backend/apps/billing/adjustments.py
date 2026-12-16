"""
Discounts on a folio, and taking back a charge that was posted by mistake (void_charge).

A discount is worked out on the charges before tax and is posted as negative charge
lines, one per kind of revenue (room, food, other), each with its share of the tax
taken off too - the same as if the goods had been sold at the lower price. Because
the lines are charges, folio totals, invoices and revenue reports all count the
discount once. Cancelling it posts the same lines back with the opposite sign.
"""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.core.money import format_money, property_currency

from .models import RESTAURANT_CATEGORY, ChargeCode, FolioCharge, FolioDiscount, Invoice
from .taxes import opposite, part_of, person_tax
from .payments import PaymentError, _after_change, clean_reason, lock_folio, to_cents, replay_of

# charge category -> the code its discount lines carry. The codes are inactive so
# that nobody can pick them when posting a normal charge.
GROUPS = {
    'ROOM': ('DISC-ROOM', 'Discount on room'),
    'FOOD': ('DISC-FOOD', 'Discount on food and drinks'),
    'OTHER': ('DISC-OTHER', 'Discount on other charges'),
}
DISCOUNT_CODES = tuple(code for code, _name in GROUPS.values())


def _group(category):
    return category if category in GROUPS else 'OTHER'


def _charge_code(group):
    code, name = GROUPS[group]
    return ChargeCode.objects.get_or_create(
        code=code, defaults={'name': name, 'category': group, 'is_taxable': False, 'is_active': False},
    )[0]


def net_charges(folio):
    """
    {group: [net amount, tax, tax parts of each taxed charge]} of the hotel's own charges on
    the folio, discounts included, without taxes per person: a discount does not lower those.
    What a connected restaurant charged to the room is not the hotel's to reduce.
    """
    out = {group: [Decimal('0'), Decimal('0'), []] for group in GROUPS}
    rows = FolioCharge.objects.filter(folio_id=folio.pk).exclude(
        charge_code__category=RESTAURANT_CATEGORY).values_list('charge_code__category', 'amount', 'tax_amount', 'tax_parts')
    for category, amount, tax, parts in rows:
        group = out[_group(category)]
        group[0] += amount
        group[1] += tax - person_tax(parts)
        if tax:
            group[2].append(parts)
    return out


def _post_line(discount, group, description, amount, tax, user, tax_parts=()):
    FolioCharge(
        folio=discount.folio, charge_code=_charge_code(group), description=description[:200], quantity=1,
        unit_price=amount, tax_amount=tax, tax_parts=list(tax_parts), posted_by=user, discount=discount,
        charge_date=_today(discount.folio),
    ).save(keep_tax_amount=True)


def _today(folio):
    from apps.core.business_date import property_today
    return property_today(folio.hotel)


def _shift_invoice(folio, amount, tax):
    """
    The folio's latest invoice follows the discount: its amounts were copied from the
    folio when it was made.
    """
    invoice = Invoice.objects.filter(folio_id=folio.pk).exclude(
        status=Invoice.Status.CANCELLED).order_by('-created_at', '-id').first()
    if invoice is None:
        return
    invoice.subtotal = max(invoice.subtotal + amount, Decimal('0'))
    invoice.tax_amount = max(invoice.tax_amount + tax, Decimal('0'))
    invoice.total = invoice.subtotal + invoice.tax_amount
    invoice.save(update_fields=['subtotal', 'tax_amount', 'total'])


@transaction.atomic
def apply_discount(folio, *, discount_type, value, reason, user=None, key=None):
    """Give a discount on what is on the folio now. Returns the FolioDiscount."""
    value = to_cents(value)
    lock_folio(folio)
    earlier = replay_of(FolioDiscount.objects.filter(folio=folio), key, discount_type=discount_type, value=value)
    if earlier:
        return earlier

    reason = clean_reason(reason)
    if value <= 0:
        raise PaymentError('The discount must be greater than zero.', 'INVALID_AMOUNT', field='value')
    groups = {g: v for g, v in net_charges(folio).items() if v[0] > 0}
    total = sum((v[0] for v in groups.values()), Decimal('0'))
    if total <= 0:
        raise PaymentError('There are no charges on this folio to give a discount on.', 'NOTHING_TO_DISCOUNT')
    if discount_type == FolioDiscount.DiscountType.PERCENT:
        if value > 100:
            raise PaymentError('A discount cannot be more than 100%.', 'DISCOUNT_TOO_HIGH', field='value')
        amount = to_cents(total * value / 100)
    else:
        amount = value
    if amount > total:
        raise PaymentError(f'The discount cannot be more than the charges before tax ({format_money(total, property_currency(folio.hotel))}).',
                           'DISCOUNT_TOO_HIGH', field='value', maximum=str(total))
    if amount <= 0:
        raise PaymentError('The discount is too small.', 'INVALID_AMOUNT', field='value')

    # share it over the kinds of revenue; the last one takes the rounding
    lines, left = [], amount
    names = list(groups)
    for i, group in enumerate(names):
        net, tax, _parts = groups[group]
        part = left if i == len(names) - 1 else min(to_cents(amount * net / total), left)
        part = min(part, net)
        left -= part
        if part > 0:
            lines.append([group, part, to_cents(tax * part / net) if tax > 0 else Decimal('0')])
    if left > 0:   # a cent that did not fit in the last group
        for line in lines:
            room = groups[line[0]][0] - line[1]
            extra = min(room, left)
            line[1] += extra
            left -= extra

    discount = FolioDiscount.objects.create(
        folio=folio, discount_type=discount_type, value=value, amount=amount,
        tax_amount=sum((tax for _g, _a, tax in lines), Decimal('0')), reason=reason, created_by=user,
        idempotency_key=key or None,
    )
    percent = f' ({value.normalize():f}%)' if discount_type == FolioDiscount.DiscountType.PERCENT else ''
    for group, part, tax in lines:
        _post_line(discount, group, f'{GROUPS[group][1]}{percent}', -part, -tax, user,
                   part_of(groups[group][2], -part / groups[group][0], -tax))
    _shift_invoice(folio, -discount.amount, -discount.tax_amount)
    _after_change(folio, user)
    return discount


@transaction.atomic
def cancel_discount(discount, *, reason, user=None):
    """Take a discount back: the same lines with the opposite sign."""
    reason = clean_reason(reason)
    folio = lock_folio(discount.folio)
    discount.refresh_from_db()
    discount.folio = folio
    if discount.cancelled_at:
        raise PaymentError('This discount is already cancelled.', 'ALREADY_CANCELLED', 409)
    for line in list(discount.lines.select_related('charge_code').order_by('id')):
        _post_line(discount, _group(line.charge_code.category), f'Cancelled: {line.description}',
                   -line.amount, -line.tax_amount, user, opposite(line.tax_parts))
    discount.cancelled_at = timezone.now()
    discount.cancelled_by = user
    discount.cancel_reason = reason
    discount.save(update_fields=['cancelled_at', 'cancelled_by', 'cancel_reason'])
    _shift_invoice(folio, discount.amount, discount.tax_amount)
    _after_change(folio, user)
    return discount


@transaction.atomic
def void_charge(charge, *, reason, user=None):
    """
    Take back one of the hotel's own charges: an opposite line of today, with the same
    tax, so the folio, the tax and the revenue go down by what the mistake had added and
    both lines stay to be seen. Returns that line. An invoice that was given to the guest
    stays as it is; a draft follows.
    """
    reason = clean_reason(reason)
    folio = lock_folio(charge.folio)
    charge.refresh_from_db()
    charge.folio = folio
    if charge.charge_code.category == RESTAURANT_CATEGORY:
        raise PaymentError('Only the restaurant can take this charge back.', 'RESTAURANT_CHARGE', 409)
    if charge.discount_id:
        raise PaymentError('This line is part of a discount. Cancel the discount instead.', 'IS_DISCOUNT', 409)
    if charge.void_of_id:
        raise PaymentError('This line takes back a charge. It cannot be voided itself.', 'IS_VOID', 409)
    if FolioCharge.objects.filter(void_of=charge).exists():
        raise PaymentError('This charge is already voided.', 'ALREADY_VOIDED', 409)
    if folio.status != folio.Status.OPEN:
        raise PaymentError('This bill is closed, so its charges cannot be voided.', 'FOLIO_CLOSED', 409)
    if folio.discounts.filter(cancelled_at=None, created_at__gte=charge.posted_at).exists():
        raise PaymentError('A discount was given on this charge. Cancel the discount first, then void the charge '
                           'and give the discount again.', 'HAS_DISCOUNT', 409)
    line = FolioCharge(
        folio=folio, charge_code=charge.charge_code, description=f'Voided: {charge.description}'[:200],
        quantity=charge.quantity, unit_price=-charge.unit_price, tax_amount=-charge.tax_amount,
        tax_parts=opposite(charge.tax_parts),
        charge_date=_today(folio), reference=f'VOID:{charge.pk}', posted_by=user, void_of=charge, void_reason=reason)
    line.save(keep_tax_amount=True)
    folio.refresh_from_db()
    if not Invoice.objects.filter(folio_id=folio.pk).exclude(
            status__in=(Invoice.Status.CANCELLED, Invoice.Status.DRAFT)).exists():
        _shift_invoice(folio, line.amount, line.tax_amount)
    _after_change(folio, user)
    # a tax per person that was put right because the number of guests changed goes with its night
    for more in FolioCharge.objects.filter(folio=folio, reference=f'GUESTS:{charge.pk}', voided_by_line=None, void_of=None):
        void_charge(more, reason=reason, user=user)
    return line
