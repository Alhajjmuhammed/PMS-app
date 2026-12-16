"""Every paged list comes in an order in which no two rows are equal."""
import pytest
from django.apps import apps
from django.db.models import Count

from api.pagination import in_fixed_order
from apps.guests.models import Guest
from tests.money_helpers import client, make_guest, make_hotel, user_for

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize('model', [m for m in apps.get_models() if m.__module__.startswith('apps.')],
                         ids=lambda m: m.__name__)
def test_the_id_decides_between_equal_rows(model):
    for rows in (model.objects.all(), model.objects.order_by()):
        ordered = in_fixed_order(rows)
        assert ordered.ordered and {'pk', '-pk', 'id', '-id'} & {
            x for x in (ordered.query.order_by or model._meta.ordering) if isinstance(x, str)}
        list(ordered[:2])


def test_what_has_no_rows_of_its_own_is_left_alone():
    for rows in (Guest.objects.values('nationality').annotate(n=Count('id')), Guest.objects.all()[:5], [1, 2]):
        assert in_fixed_order(rows) is rows


def test_pages_hold_each_row_once():
    h = make_hotel('LO')
    for _ in range(7):
        make_guest(h['hotel'])   # all with the same first name
    c = client(user_for(h['hotel']))
    seen = [g['id'] for page in (1, 2, 3, 4) for g in c.get(
        f'/api/v1/guests/?page_size=2&page={page}&ordering=created_at').data['results']]
    assert sorted(seen) == sorted(Guest.objects.values_list('pk', flat=True))
