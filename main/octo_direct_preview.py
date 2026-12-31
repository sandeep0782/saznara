"""Local development, paired device, aggregate-only order preview.

Not a production endpoint, marketplace authorization, or sync worker.
The operator's explicit preview action sends visible rows. No order,
observation, report, run, lock, cursor or schedule is created or changed.
"""
import json
import re
from django.conf import settings
from django.core.exceptions import PermissionDenied, RequestDataTooBig
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from main.models import MarketplaceOrderItem, OctoReportIntegration
from main.octo_connector import authorized_account, digest
from main.services.octo_direct_status_review import FIELDS, issue_proposal
from main.services.octo_direct_preview import (
    PreviewError, compare_preview, validate_preview,
)


MAX_BODY_BYTES = 65536


@csrf_exempt
@never_cache
@require_POST
def octo_direct_order_preview(request):
    # Never exposed on production, even with a valid upload connector token.
    if (
        not settings.DEBUG
        or request.get_host() != "127.0.0.1:8000"
        or request.META.get("REMOTE_ADDR") not in {"127.0.0.1", "::1"}
        or request.headers.get("X-OCTo-Preview") != "read-only-v1"
    ):
        return JsonResponse({"code": "preview_not_available"}, status=403)

    match = re.fullmatch(
        r"Bearer ([A-Za-z0-9_-]{43})", request.headers.get("Authorization", "")
    )
    if not match:
        return JsonResponse({"code": "unauthorized"}, status=401)
    integration = OctoReportIntegration.objects.select_related(
        "account", "account__seller", "account__seller__user"
    ).filter(
        token_digest=digest(match.group(1)),
        enabled=True,
        expires_at__gt=timezone.now(),
    ).first()
    if integration is None:
        return JsonResponse({"code": "unauthorized"}, status=401)
    try:
        account, user = authorized_account(integration)
    except PermissionDenied:
        return JsonResponse({"code": "account_unavailable"}, status=403)
    if account.marketplace != "MEESHO":
        return JsonResponse({"code": "marketplace_mismatch"}, status=403)
    if request.content_type != "application/json":
        return JsonResponse({"code": "json_required"}, status=415)
    try:
        length = int(request.META.get("CONTENT_LENGTH") or "0")
        if length < 1 or length > MAX_BODY_BYTES:
            return JsonResponse({"code": "invalid_content_length"}, status=413)
        raw = request.body
        if len(raw) != length or len(raw) > MAX_BODY_BYTES:
            return JsonResponse({"code": "invalid_content_length"}, status=413)
        payload = json.loads(raw)
        orders = validate_preview(payload, seller_account_id=account.seller_account_id)
    except PreviewError as exc:
        code = str(exc)
        return JsonResponse({"code": code}, status=403 if code.endswith("_mismatch") else 422)
    except (ValueError, UnicodeError, RequestDataTooBig, RecursionError):
        return JsonResponse({"code": "invalid_request"}, status=400)

    # Tenant scope is derived from the token, not from the submitted data.
    rows = list(MarketplaceOrderItem.objects.filter(
        order__marketplace_account_id=account.pk,
        marketplace_order_item_id__in=[
            row["marketplace_order_item_id"] for row in orders
        ],
    ).values(*FIELDS))

    return JsonResponse({
        "code": "preview_completed",
        "mode": "local_read_only",
        "source_verified": False,
        **compare_preview(orders, rows),
        **issue_proposal(integration=integration, account=account, user=user, orders=orders, database_rows=rows),
    })
