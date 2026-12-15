from django.utils import timezone


class PropertyTimeZoneMiddleware:
    """
    Every request starts and ends in the server's time zone. API requests switch to their
    property's once the user is known (api/perms.py install()); without this the zone of
    one hotel would stay on the worker thread for the next request.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        timezone.deactivate()
        try:
            return self.get_response(request)
        finally:
            timezone.deactivate()
