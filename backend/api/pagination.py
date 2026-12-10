from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """
    50 per page by default; clients may ask for up to 1000 with ?page_size=.
    (Plain PageNumberPagination ignores page_size, which silently cut every
    list in the web app off at 50 rows.)
    """
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 1000
