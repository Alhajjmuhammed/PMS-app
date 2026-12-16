from django.db.models import QuerySet
from rest_framework.pagination import PageNumberPagination


def in_fixed_order(rows):
    """
    The same order for every page. Rows that are equal in the order of the list (the same
    date, the same name), and lists without any order, come in whatever order the database
    likes, so one could be on two pages and another on none: the id decides.
    """
    if not isinstance(rows, QuerySet):
        return rows
    query = rows.query
    if query.combinator or query.is_sliced or query.distinct_fields or query.extra_order_by or rows._fields is not None:
        return rows
    order = list(query.order_by or (query.get_meta().ordering if query.default_ordering else ()))
    if {'pk', '-pk', 'id', '-id', '?'} & {x for x in order if isinstance(x, str)}:
        return rows
    return rows.order_by(*order, 'pk')


class StandardPagination(PageNumberPagination):
    """
    50 per page by default; clients may ask for up to 1000 with ?page_size=.
    (Plain PageNumberPagination ignores page_size, which silently cut every
    list in the web app off at 50 rows.)
    """
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 1000

    def paginate_queryset(self, queryset, request, view=None):
        return super().paginate_queryset(in_fixed_order(queryset), request, view)
