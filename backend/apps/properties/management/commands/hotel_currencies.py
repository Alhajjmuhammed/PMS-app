"""
Before going live: every hotel's currency next to some of its room prices. Hotels made
by an older version may still say USD, the old default, while their prices are in
shillings. Only reads; the currency is changed on the Property page.

    python manage.py hotel_currencies
"""
from django.core.management.base import BaseCommand

from apps.billing.exchange import current_rate
from apps.core.money import format_money, property_currency
from apps.properties.currency import counts, looks_wrong, room_prices
from apps.properties.models import Property


class Command(BaseCommand):
    help = 'List the currency of each hotel with some room prices (changes nothing).'

    def handle(self, *args, **options):
        check = 0
        for prop in Property.objects.order_by('name', 'id'):
            currency, prices, rate = property_currency(prop), room_prices(prop), current_rate(prop)
            self.stdout.write(f'\n{prop.name} ({prop.code}){"" if prop.is_active else ", not active"}')
            self.stdout.write(f'  currency:  {currency or "NOT SET"}')
            self.stdout.write('  rooms:     ' + (', '.join(
                f'{name} {format_money(price, currency)}' for name, price in prices) or 'no price yet'))
            self.stdout.write(f'  second:    {rate or "none"}')
            self.stdout.write('  has:       ' + ', '.join(
                f'{number} {what.replace("_", " ")}' for what, number in counts(prop).items()))
            doubt = looks_wrong(currency, prices)
            if doubt or not currency:
                check += 1
                self.stdout.write(f'  CHECK:     {doubt or "this hotel has no currency"}')
        self.stdout.write(f'\n{Property.objects.count()} hotels, {check} to check. Nothing was changed.')
