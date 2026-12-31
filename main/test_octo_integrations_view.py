from unittest.mock import MagicMock, patch
from django.test import SimpleTestCase, RequestFactory
from main.octo_integrations_view import owner_can_manage, issue_account_token, octo_integrations, NONCE

class IntegrationPageTests(SimpleTestCase):
    def setUp(self):
        self.user = MagicMock(pk=12, is_authenticated=True)
        self.account = MagicMock(pk=1, marketplace="MEESHO", is_active=True)
        self.account.seller.user_id = 12
        self.factory = RequestFactory()

    def post(self, account_id=1, action="issue", nonce="a"*43):
        request = self.factory.post("/octo/integrations/", {"account_id":account_id, "action":action, "nonce":nonce})
        request.user = self.user
        request.session = {NONCE:"a"*43}
        request._dont_enforce_csrf_checks = True
        return request

    def test_owner_permissions(self):
        self.assertTrue(owner_can_manage(self.user,self.account,False))
        self.assertFalse(owner_can_manage(self.user,self.account,True))
        self.account.seller.user_id=99
        self.assertFalse(owner_can_manage(self.user,self.account,False))

    @patch("main.views.octo_report_account_scope")
    @patch("main.octo_integrations_view.issue_account_token")
    def test_admin_cannot_issue(self, issue, scope):
        scope.return_value=(True,MagicMock())
        self.assertEqual(octo_integrations(self.post()).status_code,403)
        issue.assert_not_called()

    @patch("main.views.octo_report_account_scope")
    @patch("main.octo_integrations_view.issue_account_token")
    def test_cross_tenant_post_blocked(self, issue, scope):
        accounts=MagicMock()
        accounts.filter.return_value.first.return_value=None
        scope.return_value=(False,accounts)
        self.assertEqual(octo_integrations(self.post(account_id=999)).status_code,403)
        issue.assert_not_called()

    @patch("main.views.octo_report_account_scope")
    def test_expired_nonce(self, scope):
        scope.return_value=(False,MagicMock())
        self.assertEqual(octo_integrations(self.post(nonce="invalid")).status_code,400)

    @patch("main.octo_integrations_view.OctoReportIntegration.objects")
    @patch("main.octo_integrations_view.reference_map")
    @patch("main.octo_integrations_view.authorized_account")
    def test_issue_digest_only(self, authorize, refs, manager):
        refs.return_value={1:{"5440976"}}
        from main.models import MarketplaceAccount
        account=MarketplaceAccount(id=1,marketplace="MEESHO")
        token=issue_account_token(account,"5440976")
        self.assertEqual(len(token),43)
        data=manager.update_or_create.call_args.kwargs["defaults"]
        import hashlib
        self.assertEqual(data["token_digest"],hashlib.sha256(token.encode("ascii")).hexdigest())
        self.assertNotIn(token,repr(data))
        self.assertEqual(data["report_ref"],"5440976")

    @patch("main.octo_integrations_view.OctoReportIntegration.objects")
    @patch("main.octo_integrations_view.reference_map")
    @patch("main.octo_integrations_view.authorized_account")
    def test_ambiguous_report_reference_blocked(self, authorize, refs, manager):
        refs.return_value={1:{"5440976","4451056"}}
        from main.models import MarketplaceAccount
        account=MarketplaceAccount(id=1,marketplace="MEESHO")
        with self.assertRaises(ValueError):
            issue_account_token(account,"5440976")
        manager.update_or_create.assert_not_called()

    @patch("main.views.octo_report_account_scope")
    @patch("main.octo_integrations_view.OctoReportIntegration.objects")
    def test_supplier_revoke_own_token(self, manager, scope):
        accounts=MagicMock()
        accounts.filter.return_value.first.return_value=self.account
        scope.return_value=(False,accounts)
        self.assertEqual(octo_integrations(self.post(action="revoke")).status_code,302)
        manager.filter.assert_called_once_with(account=self.account)
        manager.filter.return_value.update.assert_called_once_with(enabled=False)
