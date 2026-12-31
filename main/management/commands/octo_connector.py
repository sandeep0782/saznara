import secrets
from datetime import timedelta
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from main.models import MarketplaceAccount, MarketplaceImportBatch, OctoReportIntegration
from main.octo_connector import digest, filename_ref, authorized_account

class Command(BaseCommand):
    help = "Issue, revoke, or inspect a Meesho report integration token."
    def add_arguments(self, parser):
        parser.add_argument("action", choices=["issue", "revoke", "status"])
        parser.add_argument("--account", type=int, required=True)
        parser.add_argument("--report-ref")
        parser.add_argument("--days", type=int, default=90)

    def handle(self, *args, **options):
        try:
            account = MarketplaceAccount.objects.select_related("seller__user").get(pk=options["account"], marketplace="MEESHO")
        except MarketplaceAccount.DoesNotExist:
            raise CommandError("Meesho account not found.")
        action = options["action"]
        if action == "revoke":
            OctoReportIntegration.objects.filter(account=account).update(enabled=False)
            self.stdout.write("Token revoked.")
            return
        if action == "status":
            connector = OctoReportIntegration.objects.filter(account=account).first()
            if connector is None:
                self.stdout.write("Not configured.")
                return
            self.stdout.write(f"Account: {account.account_name} ({account.seller_account_id}) | enabled: {connector.enabled} | expires: {connector.expires_at}")
            for sync in connector.sync_history.order_by("-pk")[:10]:
                self.stdout.write(f"{sync.created_at} | {sync.status} | {sync.detail} | report #{sync.batch_id}")
            return
        from django.core.exceptions import PermissionDenied
        try:
            authorized_account(OctoReportIntegration(account=account))
        except PermissionDenied:
            raise CommandError("Account's supplier is not active or authorized.")
        ref = options["report_ref"]
        if not ref or not ref.isascii() or not ref.isdigit() or len(ref) > 32 or not 1 <= options["days"] <= 365:
            raise CommandError("Provide the known filename reference and a lifetime of 1 to 365 days.")
        # Confirm the marker against a report previously stored for this account.
        known = False
        for filename in MarketplaceImportBatch.objects.filter(marketplace_account=account, report_type="orders", status="completed").values_list("file_name", flat=True):
            try:
                known = known or filename_ref(filename) == ref
            except ValueError:
                pass
        if not known:
            raise CommandError("Reference not found in this account's existing order reports.")
        token = secrets.token_urlsafe(32)
        OctoReportIntegration.objects.update_or_create(account=account, defaults={
            "token_digest": digest(token), "report_ref": ref, "enabled": True,
            "expires_at": timezone.now() + timedelta(days=options["days"]),
        })
        self.stdout.write(f"Account: {account.account_name} ({account.seller_account_id})")
        self.stdout.write("Copy this token privately; it is shown once. Issuing again revokes the old token.")
        self.stdout.write(token)
