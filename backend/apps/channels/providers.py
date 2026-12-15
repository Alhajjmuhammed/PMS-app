"""
Sending rooms and prices to booking sites (Booking.com, Expedia, Airbnb ...).

Nobody is connected today. Booking sites do not talk to a hotel's own system directly:
it goes through a channel-manager company with which the hotel has a contract. When there
is one, write one class for it here (or in an app of its own):

    class AcmeProvider(ChannelProvider):
        name = 'Acme'
        def is_connected(self, property_channel): ...   # keys and hotel id are there
        def send(self, property_channel, kind, payload): ...              # POST, return only when accepted

and set CHANNEL_PROVIDER=path.to.AcmeProvider in .env. payloads.py builds what to send,
sync.py calls the provider and keeps the log. Without a provider every sync answers "not
connected": a success is only ever reported after the provider accepted the data.
"""
import logging

from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)

AVAILABILITY = 'availability'
RATES = 'rates'

NOT_CONNECTED_TEXT = (
    'Rooms and prices are not sent to booking sites, because this system is not connected to them. '
    'Please update them by hand on the booking site.')


class ProviderError(Exception):
    """The provider did not accept the data. The text is shown to staff."""


class ChannelProvider:
    name = ''

    def is_connected(self, property_channel):
        """Is everything there to send for this hotel and this booking site?"""
        raise NotImplementedError

    def send(self, property_channel, kind, payload):
        """
        Send one payload (payloads.py); kind is AVAILABILITY or RATES. Return the
        provider's reference only after it accepted the data; else raise ProviderError.
        """
        raise NotImplementedError


def get_provider(property_channel):
    """The provider that really can send for this connection, or None."""
    path = getattr(settings, 'CHANNEL_PROVIDER', '')
    if not path:
        return None
    try:
        provider = import_string(path)()
        return provider if provider.is_connected(property_channel) is True else None
    except Exception:
        logger.exception('CHANNEL_PROVIDER %s cannot be used', path)
        return None
