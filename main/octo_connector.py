"""Account-scoped, bearer-only order report ingestion."""
import hashlib
import logging
import re
from datetime import date
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.http.multipartparser import MultiPartParserError
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from main.models import OctoReportIntegration, OctoReportSync, MarketplaceProcessingRun
from main.services.octo_report_timestamp import auto_report_version
from main.services.octo_report_version import normalize_report_timestamp, ReportVersionError
from main.services.octo_raw_import import import_marketplace_report, DuplicateReportError, RawImportError
from main.services.octo_order_processing import process_order_reports, preview_order_processing, OrderProcessingError, PROCESSORS

LOG = logging.getLogger(__name__)
MAX_FILE = 20 * 1024 * 1024

def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()

def filename_ref(filename):
    m = re.fullmatch(r"Orders_\d{4}-\d{2}-\d{2}_\d{4}-\d{2}-\d{2}_\d{4}-\d{2}-\d{2}_\d{2}_\d{2}-\d{2}_\d{2}_(\d+)(?: *\(\d+\))*\.csv", filename, re.I)
    if not m:
        raise ValueError("An original Meesho Orders CSV filename is required.")
    return m.group(1)

def authorized_account(integration):
    from main.views import octo_report_account_scope
    account = integration.account
    user = account.seller.user
    if not account.is_active or account.marketplace != "MEESHO" or not user or not user.is_active:
        raise PermissionDenied
    if not account.seller.is_active or not account.seller.is_approved or account.seller.user_role != "Supplier":
        raise PermissionDenied
    _, accounts = octo_report_account_scope(user)
    if not accounts.filter(pk=account.pk).exists():
        raise PermissionDenied
    return account, user

def finish(sync, status, detail, http_status=200, **data):
    sync.status = status
    sync.detail = detail
    sync.finished_at = timezone.now()
    sync.save(update_fields=["status", "detail", "finished_at", "batch"])
    return JsonResponse({"status": status, "code": detail, **data}, status=http_status)

def record_failure(batch, processor, started_at, error_message, user):
    MarketplaceProcessingRun.objects.create(import_batch=batch, processor_name=processor.PROCESSOR_NAME, processor_version=processor.PROCESSOR_VERSION, status='failed', processed_by=user, started_at=started_at, completed_at=timezone.now(), error_details=[{'error': error_message}], processing_metadata={'mode': 'report_upload_processing'})

@csrf_exempt
@never_cache
@require_POST
def upload_order_report(request):
    # Local development may use HTTP; remote requests must use HTTPS.
    local = (settings.DEBUG and request.META.get("REMOTE_ADDR") in {"127.0.0.1", "::1"}
             and request.get_host().split(":")[0] in {"localhost", "127.0.0.1"})
    if not request.is_secure() and not local:
        return JsonResponse({"code": "https_required"}, status=400)
    token = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", request.headers.get("Authorization", ""))
    if not token:
        return JsonResponse({"code": "unauthorized"}, status=401)
    integration = OctoReportIntegration.objects.select_related("account", "account__seller", "account__seller__user").filter(
        token_digest=digest(token.group(1)), enabled=True, expires_at__gt=timezone.now()
    ).first()
    if integration is None:
        return JsonResponse({"code": "unauthorized"}, status=401)
    try:
        account, user = authorized_account(integration)
    except PermissionDenied:
        return JsonResponse({"code": "account_unavailable"}, status=403)
    try:
        length = int(request.META.get("CONTENT_LENGTH") or "0")
        if length <= 0:
            return JsonResponse({"code": "content_length_required"}, status=411)
        if length > MAX_FILE + 65536:
            return JsonResponse({"code": "file_too_large"}, status=413)
        if request.content_type != "multipart/form-data":
            return JsonResponse({"code": "multipart_required"}, status=415)
        files = request.FILES.getlist("report_file")
    except (ValueError, MultiPartParserError):
        return JsonResponse({"code": "invalid_request"}, status=400)
    if len(files) != 1 or set(request.FILES.keys()) != {"report_file"} or request.POST:
        return JsonResponse({"code": "one_report_file_required"}, status=400)
    uploaded = files[0]
    if not 0 < uploaded.size <= MAX_FILE:
        return JsonResponse({"code": "invalid_file_size"}, status=413)

    sync = OctoReportSync.objects.create(integration=integration, filename=uploaded.name[:255])
    try:
        if filename_ref(uploaded.name) != integration.report_ref:
            return finish(sync, "rejected", "filename_account_mismatch", 403)
        version = normalize_report_timestamp(auto_report_version("MEESHO", uploaded.name))
        start, end = map(date.fromisoformat, re.findall(r"\d{4}-\d{2}-\d{2}", uploaded.name)[:2])
    except (ValueError, ReportVersionError) as exc:
        return finish(sync, "rejected", "invalid_report_version", 422, message=str(exc))
    try:
        batch = import_marketplace_report(
            marketplace_account=account, uploaded_file=uploaded, uploaded_by=user,
            report_type="orders", period_start=start, period_end=end, orders_only=True,
            report_generated_at=version, report_version_source="filename", enforce_report_version=True,
        )
    except DuplicateReportError:
        from main.services.octo_adapters.meesho_duplicates import (
            resolve_duplicate_report,
        )

        try:
            resolution = resolve_duplicate_report(
                account_id=account.pk,
                uploaded_file=uploaded,
                report_generated_at=version,
                period_start=start,
                period_end=end,
            )

        except Exception:
            LOG.exception("OCTO duplicate resolution failed")
            return finish(
                sync,
                "failed",
                "duplicate_resolution_failed",
                500,
            )

        if (
            resolution.assessment == "ALREADY_PROCESSED"
            and resolution.http_status == 200
            and resolution.batch_id is not None
        ):
            sync.batch_id = resolution.batch_id

            return finish(
                sync,
                "duplicate",
                "already_processed",
                200,
                batch_id=resolution.batch_id,
            )

        return finish(
            sync,
            "rejected",
            resolution.code,
            409,
        )
    except RawImportError as exc:
        return finish(sync, "rejected", "report_rejected", 422, message=str(exc))
    except Exception:
        LOG.exception("OCTO connector import failed; sync=%s", sync.pk)
        return finish(sync, "failed", "import_failed", 500)

    sync.batch = batch
    sync.save(update_fields=["batch"])
    if batch.report_type != "orders" or batch.status != "completed":
        return finish(sync, "stored", "not_eligible", 202, batch_id=batch.pk)
    if batch.processing_runs.filter(status="completed").exists():
        return finish(sync, "processed", "already_processed", batch_id=batch.pk)
    processor = PROCESSORS[account.marketplace]
    started_at = timezone.now()
    try:
        # Check permissions again before creating permanent order records.
        authorized_account(integration)
        preview = preview_order_processing(batch.pk)
        if preview["failed_rows"] or preview["conflicting_rows"]:
            raise OrderProcessingError("Report contains invalid or conflicting order rows.")
        if not preview["valid_rows"]:
            return finish(sync, "stored", "no_order_rows", 202, batch_id=batch.pk)
        process_order_reports(account_id=account.pk, batch_ids=[batch.pk], processed_by=user)
    except Exception as exc:
        LOG.exception("OCTO connector processing failed; batch=%s", batch.pk)
        error_message = str(exc)[:1000] if isinstance(exc, OrderProcessingError) else "Order processing failed. Check server logs."
        try:
            record_failure(batch, processor, started_at, error_message, user)
        except Exception:
            LOG.exception("Could not record OCTO processing failure; batch=%s", batch.pk)
        return finish(sync, "failed", "processing_failed", 422, batch_id=batch.pk, message=error_message)
    return finish(sync, "processed", "processed", 201, batch_id=batch.pk)
