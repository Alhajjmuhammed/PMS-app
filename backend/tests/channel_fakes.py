"""A channel-manager company that exists only in tests."""
from apps.channels.providers import ChannelProvider, ProviderError


class FakeProvider(ChannelProvider):
    name = 'Fake'
    sent = []
    connected = True
    error = None

    def is_connected(self, property_channel):
        return self.connected

    def send(self, property_channel, kind, payload):
        if self.error:
            raise self.error
        self.sent.append((property_channel.pk, kind, payload))
        return 'ref-1'


REFUSED = ProviderError('Unknown room code DLX-1')
