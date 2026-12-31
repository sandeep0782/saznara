from datetime import timedelta
from unittest.mock import MagicMock, patch
from django.test import SimpleTestCase, RequestFactory
from django.utils import timezone
from django.http import Http404
from main.services.octo_channel_health import connection_state, transfer_state
from main.octo_channel_health_view import octo_channel_health

class ChannelHealthTests(SimpleTestCase):
    def test_new_pair_not_verified(self):
        now = timezone.now()
        self.assertEqual(connection_state(True, True, True, now+timedelta(days=1),
            None, now, now)[0], "Paired · not verified")
    def test_valid_recent_check(self):
        now = timezone.now()
        self.assertEqual(connection_state(True, True, True, now+timedelta(days=1),
            now, now-timedelta(minutes=1), now)[0], "Recently verified")
    def test_rotated_pair_not_verified(self):
        now = timezone.now()
        self.assertIsNone(connection_state(True, True, True, now+timedelta(days=1),
            now-timedelta(minutes=2), now-timedelta(minutes=1), now)[2])
    def test_expired_pair(self):
        now = timezone.now()
        self.assertEqual(connection_state(True, True, True, now, now, now, now)[0],
            "Authorization expired")
    def test_stale_and_duplicate_not_success(self):
        now = timezone.now()
        self.assertEqual(connection_state(True, True, True, now+timedelta(days=1),
            now-timedelta(hours=1), now-timedelta(days=1), now)[0], "Verification overdue")
        self.assertNotEqual(transfer_state("duplicate")[1], "success")
    @patch("main.views.octo_report_account_scope")
    @patch("main.octo_channel_health_view.OctoReportSync.objects")
    @patch("main.octo_channel_health_view.get_object_or_404", side_effect=Http404)
    def test_scope_precedes_history(self, lookup, syncs, scope):
        scoped = MagicMock()
        accounts = MagicMock()
        accounts.select_related.return_value.order_by.return_value = scoped
        scope.return_value = (False, accounts)
        request = RequestFactory().get("/octo/integrations/health/999/")
        request.user = MagicMock(is_authenticated=True, is_active=True)
        with self.assertRaises(Http404):
            octo_channel_health(request, account_id=999)
        lookup.assert_called_once_with(scoped, pk=999)
        syncs.filter.assert_not_called()
    def test_inactive_user(self):
        request = RequestFactory().get("/octo/integrations/health/")
        request.user = MagicMock(is_authenticated=True, is_active=False)
        self.assertEqual(octo_channel_health(request).status_code, 403)
    def test_post_rejected(self):
        request = RequestFactory().post("/octo/integrations/health/")
        request.user = MagicMock(is_authenticated=True, is_active=True)
        self.assertEqual(octo_channel_health(request).status_code, 405)
