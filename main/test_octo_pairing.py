from unittest.mock import MagicMock, patch
from django.test import SimpleTestCase, RequestFactory, override_settings
from django.utils import timezone
from main.models import MarketplaceAccount
from main.octo_pairing import octo_connector_identity, octo_connector_pair, bind_digest, PAIR_NONCE

@override_settings(DEBUG=True, ALLOWED_HOSTS=["127.0.0.1","saznara.com"])
class PairingTests(SimpleTestCase):
    def setUp(self):
        self.factory=RequestFactory()
        self.user=MagicMock(pk=12,is_authenticated=True)
    def get(self, token=""):
        return self.factory.get("/octo/api/v1/connector/account/", HTTP_HOST="127.0.0.1:8000",
            HTTP_AUTHORIZATION="Bearer "+token)
    def post(self, pk=1, confirm="yes"):
        r=self.factory.post("/octo/integrations/pair/",{"account_id":pk,"nonce":"n"*43,"credential_digest":"a"*64,"confirm":confirm},HTTP_HOST="127.0.0.1:8000")
        r.user=self.user
        r.session={PAIR_NONCE:{"nonce":"n"*43,"expires":timezone.now().timestamp()+60}}
        r._dont_enforce_csrf_checks=True
        return r
    def test_missing_token(self):
        self.assertEqual(octo_connector_identity(self.get()).status_code,401)
    @patch("main.octo_pairing.OctoReportIntegration.objects")
    def test_invalid_token(self,manager):
        manager.select_related.return_value.filter.return_value.first.return_value=None
        self.assertEqual(octo_connector_identity(self.get("a"*43)).status_code,401)
    @patch("main.octo_pairing.authorized_account")
    @patch("main.octo_pairing.OctoReportIntegration.objects")
    def test_identity_uses_authorized_account(self,manager,authorize):
        integration=MagicMock(report_ref="123456",expires_at=timezone.now())
        manager.select_related.return_value.filter.return_value.first.return_value=integration
        authorize.return_value=(MagicMock(pk=9,account_name="Test Supplier",seller_account_id="test",marketplace="MEESHO"),self.user)
        response=octo_connector_identity(self.get("a"*43))
        self.assertEqual(response.status_code,200)
        self.assertIn(b'"account_id": 9',response.content)
    @patch("main.views.octo_report_account_scope")
    @patch("main.octo_pairing.bind_digest")
    def test_cross_tenant_pair_blocked(self,bind,scope):
        accounts=MagicMock()
        accounts.filter.return_value=accounts
        accounts.first.return_value=None
        scope.return_value=(False,accounts)
        self.assertEqual(octo_connector_pair(self.post(pk=999)).status_code,403)
        bind.assert_not_called()
    @patch("main.views.octo_report_account_scope")
    @patch("main.octo_pairing.bind_digest")
    def test_admin_pair_blocked(self,bind,scope):
        scope.return_value=(True,MagicMock())
        self.assertEqual(octo_connector_pair(self.post()).status_code,403)
        bind.assert_not_called()
    @patch("main.views.octo_report_account_scope")
    @patch("main.octo_pairing.bind_digest")
    def test_consent_required(self,bind,scope):
        accounts=MagicMock()
        accounts.filter.return_value=accounts
        a=MagicMock(marketplace="MEESHO")
        a.seller.user_id=self.user.pk
        accounts.first.return_value=a
        scope.return_value=(False,accounts)
        self.assertEqual(octo_connector_pair(self.post(confirm="no")).status_code,400)
        bind.assert_not_called()
    @patch("main.views.octo_report_account_scope")
    @patch("main.octo_pairing.bind_digest")
    def test_replayed_pair_blocked(self,bind,scope):
        accounts=MagicMock()
        accounts.filter.return_value=accounts
        scope.return_value=(False,accounts)
        r=self.post();r.session={}
        self.assertEqual(octo_connector_pair(r).status_code,400)
        bind.assert_not_called()
    @patch("main.octo_pairing.OctoReportIntegration.objects")
    @patch("main.octo_pairing.reference_map")
    @patch("main.octo_pairing.authorized_account")
    def test_binding_stores_digest(self,authorize,refs,manager):
        refs.return_value={1:{"123456"}}
        bind_digest(MarketplaceAccount(id=1,marketplace="MEESHO"),"a"*64)
        defaults=manager.update_or_create.call_args.kwargs["defaults"]
        self.assertEqual(defaults["token_digest"],"a"*64)
        self.assertEqual(defaults["report_ref"],"123456")
    @patch("main.octo_pairing.OctoReportIntegration.objects")
    def test_bad_digest(self,manager):
        with self.assertRaises(ValueError):bind_digest(MarketplaceAccount(id=1,marketplace="MEESHO"),"not-a-digest")
        manager.update_or_create.assert_not_called()
