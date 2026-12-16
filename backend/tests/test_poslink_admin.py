"""The Django admin of a system administrator cannot change what a restaurant charged to a room."""
import pytest
from django.contrib.auth import get_user_model
from django.db.models import RestrictedError
from django.test import Client

from apps.billing.models import ChargeCode, FolioCharge
from apps.poslink.models import RoomCharge

from .poslink_helpers import Connected, link_on  # noqa: F401

pytestmark = pytest.mark.usefixtures('link_on')


def test_restaurant_lines_are_only_to_look_at():
    with Connected() as c:
        status, answer = c.pos.charge(c.stay(), '11800.00')
        assert status == 201, answer
        line = RoomCharge.objects.get().folio_charge
        web = Client()
        web.force_login(get_user_model().objects.create_superuser(email='django@example.com', password='x-9-Long-one'))
        folio = f'/admin/billing/folio/{line.folio_id}/'
        page = web.get(folio + 'change/')
        assert page.status_code == 200 and line.description in page.content.decode()
        lines = [f.instance.pk for s in page.context['inline_admin_formsets'] if s.formset.model is FolioCharge
                 and s.has_change_permission for f in s.formset.initial_forms]
        assert line.pk not in lines                                  # no form to change or delete it
        code = line.charge_code
        web.post(folio + 'delete/', {'post': 'yes'})
        web.post(f'/admin/billing/chargecode/{code.pk}/change/', {'code': code.code, 'name': 'x', 'category': 'FB', 'default_amount': '0'})
        web.post(f'/admin/billing/chargecode/{code.pk}/delete/', {'post': 'yes'})
        assert ChargeCode.objects.get(pk=code.pk).category == code.category
        with pytest.raises(RestrictedError):
            line.delete()
        line.refresh_from_db()
        assert line.amount == 11800 and RoomCharge.objects.get().folio_charge_id == line.pk
