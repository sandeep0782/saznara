from unittest.mock import patch
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import signing
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import Profile
from main.models import (
    MarketplaceAccount, MarketplaceImportBatch, MarketplaceOrder,
    MarketplaceOrderItem, MarketplaceOrderObservation,
    OctoAuditEvent, OctoReportIntegration,
)
from main.services.octo_direct_status_review import (
    FIELDS, ReviewError, apply_proposal, inspect_proposal, issue_proposal
)


@patch.object(Profile, "is_profile_complete", True)
class DirectStatusReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.user = User.objects.create_user(username="direct_status_test_owner", is_active=True)
        cls.other_user = User.objects.create_user(username="direct_status_test_other", is_active=True)
        seller, _ = Profile.objects.get_or_create(user=cls.user)
        Profile.objects.filter(pk=seller.pk).update(
            user_role="Supplier", is_active=True, is_approved=True
        )
        seller.refresh_from_db()
        cls.account = MarketplaceAccount.objects.create(
            seller=seller, marketplace="MEESHO", seller_account_id="test-review",
            account_name="Direct Review Test", is_active=True
        )
        cls.now = timezone.now()
        cls.integration = OctoReportIntegration.objects.create(
            account=cls.account, token_digest="a"*64, report_ref="12345",
            enabled=True, expires_at=cls.now+timedelta(hours=1)
        )
        for n, status in enumerate(("ready_to_ship", "ready_to_ship", "shipped", "delivered")):
            order = MarketplaceOrder.objects.create(
                marketplace_account=cls.account, seller=seller,
                marketplace_order_id=f"test-order-{n}", order_date=cls.now-timedelta(days=2),
                status=status, currency="INR"
            )
            MarketplaceOrderItem.objects.create(
                order=order, marketplace_order_item_id=f"test-item-{n}",
                seller_sku="TEST-SKU", quantity=1, size="Free Size",
                status=status, reported_status=status.upper(),
                raw_data={"test": n}, last_report_generated_at=cls.now-timedelta(days=1)
            )

    def rows(self):
        return list(MarketplaceOrderItem.objects.filter(
            order__marketplace_account=self.account
        ).values(*FIELDS))

    def proposal(self, rows=None, changed_qty=False):
        if rows is None:
            rows = self.rows()
        incoming = [
            {k: row[k] for k in ("marketplace_order_item_id", "seller_sku", "quantity", "size")}
            for row in rows
        ]
        if changed_qty:
            incoming[0]["quantity"] += 1
        self.integration.refresh_from_db()
        return issue_proposal(integration=self.integration, account=self.account,
                              user=self.user, orders=incoming, database_rows=rows)

    def test_apply_two_and_preserve_original_reports(self):
        before = self.rows()
        counts = (MarketplaceImportBatch.objects.count(), MarketplaceOrderObservation.objects.count())
        plan = self.proposal()
        self.assertEqual(plan["eligible_status_updates"], 2)
        review = inspect_proposal(plan["status_proposal"], self.user)
        self.assertEqual(len(review["rows"]), 2)
        result = apply_proposal(plan["status_proposal"], self.user)
        self.assertEqual(result["updated_items"], 2)
        self.assertEqual(result["audit_events"], 2)
        self.assertEqual(OctoAuditEvent.objects.filter(
            account=self.account, event_type="browser_status_applied"
        ).count(), 2)
        self.assertEqual(MarketplaceOrderItem.objects.filter(status="shipped").count(), 3)
        self.assertEqual(MarketplaceOrderItem.objects.filter(status="delivered").count(), 1)
        self.assertEqual(MarketplaceOrder.objects.filter(status="shipped").count(), 3)
        for row in before:
            item = MarketplaceOrderItem.objects.get(pk=row["pk"])
            self.assertEqual(item.last_report_generated_at, row["last_report_generated_at"])
            self.assertEqual(item.reported_status, row["status"].upper())
            self.assertEqual(item.quantity, row["quantity"])
            self.assertEqual(item.seller_sku, row["seller_sku"])
            self.assertIn("test", item.raw_data)
        self.assertEqual(counts, (MarketplaceImportBatch.objects.count(), MarketplaceOrderObservation.objects.count()))

    def test_replay_rejected(self):
        ticket = self.proposal()["status_proposal"]
        apply_proposal(ticket, self.user)
        with self.assertRaises(ReviewError):
            apply_proposal(ticket, self.user)
        self.assertEqual(OctoAuditEvent.objects.filter(event_type="browser_status_applied").count(), 2)

    def test_wrong_user_rejected(self):
        ticket = self.proposal()["status_proposal"]
        with self.assertRaises(ReviewError):
            apply_proposal(ticket, self.other_user)
        self.assertEqual(OctoAuditEvent.objects.count(), 0)

    def test_tampered_ticket_rejected(self):
        ticket = self.proposal()["status_proposal"] + "x"
        with self.assertRaises(ReviewError):
            apply_proposal(ticket, self.user)
        self.assertEqual(OctoAuditEvent.objects.count(), 0)

    def test_revoked_pair_rejected(self):
        ticket = self.proposal()["status_proposal"]
        OctoReportIntegration.objects.filter(pk=self.integration.pk).update(enabled=False)
        with self.assertRaises(ReviewError):
            apply_proposal(ticket, self.user)
        self.assertEqual(OctoAuditEvent.objects.count(), 0)

    def test_stale_item_aborts_entire_batch(self):
        ticket = self.proposal()["status_proposal"]
        MarketplaceOrderItem.objects.filter(marketplace_order_item_id="test-item-0").update(status="delivered")
        with self.assertRaises(ReviewError):
            apply_proposal(ticket, self.user)
        self.assertEqual(MarketplaceOrderItem.objects.get(marketplace_order_item_id="test-item-1").status, "ready_to_ship")
        self.assertEqual(OctoAuditEvent.objects.count(), 0)

    def test_quantity_mismatch_is_ineligible(self):
        rows = sorted(self.rows(), key=lambda row: row["marketplace_order_item_id"])
        proposal = self.proposal(rows, changed_qty=True)
        self.assertEqual(proposal["eligible_status_updates"], 1)

    def test_no_backward_or_unchanged_proposals(self):
        rows = [row for row in self.rows() if row["status"] in {"delivered", "shipped"}]
        self.assertIsNone(self.proposal(rows)["status_proposal"])

    @override_settings(DEBUG=False, ALLOWED_HOSTS=["127.0.0.1"])
    def test_production_review_forbidden(self):
        self.client.force_login(self.user)
        ticket = self.proposal()["status_proposal"]
        response = self.client.get("/octo/direct-status-review/", {"proposal": ticket},
            HTTP_HOST="127.0.0.1:8000", REMOTE_ADDR="127.0.0.1")
        self.assertEqual(response.status_code, 403)

    @override_settings(DEBUG=True, ALLOWED_HOSTS=["127.0.0.1"])
    def test_get_review_is_read_only_and_post_requires_confirmation(self):
        self.client.force_login(self.user)
        ticket = self.proposal()["status_proposal"]
        url="/octo/direct-status-review/"
        options = {"HTTP_HOST":"127.0.0.1:8000","REMOTE_ADDR":"127.0.0.1"}
        response = self.client.get(url, {"proposal":ticket}, **options)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(OctoAuditEvent.objects.count(), 0)
        response = self.client.post(url, {"proposal":ticket}, **options)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(OctoAuditEvent.objects.count(), 0)

    @override_settings(DEBUG=True, ALLOWED_HOSTS=["127.0.0.1"])
    def test_owner_post_needs_csrf(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post("/octo/direct-status-review/",
            {"proposal":self.proposal()["status_proposal"], "confirm":"yes"},
            HTTP_HOST="127.0.0.1:8000", REMOTE_ADDR="127.0.0.1")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(OctoAuditEvent.objects.count(), 0)
