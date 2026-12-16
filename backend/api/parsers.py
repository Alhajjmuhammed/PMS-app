"""What the API reads from a request."""
from rest_framework.exceptions import ParseError
from rest_framework.parsers import JSONParser


class JSONObjectParser(JSONParser):
    """Every address of this API takes fields with names; a list or a single value is a 400, not a server error."""

    def parse(self, stream, media_type=None, parser_context=None):
        data = super().parse(stream, media_type, parser_context)
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise ParseError('Send the fields as a JSON object.')
        return data
