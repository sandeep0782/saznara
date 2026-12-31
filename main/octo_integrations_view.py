"""Supplier-owned report connector management; administrators can monitor only."""
import secrets
from datetime import timedelta
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods
from django.core.exceptions import PermissionDenied
from main.models import MarketplaceImportBatch, OctoReportIntegration, OctoReportSync
from main.octo_connector import authorized_account, digest, filename_ref

NONCE = "octo_integration_action_nonce"

def owner_can_manage(user, account, is_admin):
    return not is_admin and account.seller.user_id == user.pk and account.marketplace == "MEESHO"

def reference_map(accounts):
    refs = {}
    reports = MarketplaceImportBatch.objects.filter(
        marketplace_account__in=accounts, report_type="orders", status="completed",
        marketplace_account__marketplace="MEESHO",
    ).values_list("marketplace_account_id", "file_name")
    for account_id, name in reports.iterator():
        try:
            ref = filename_ref(name)
        except ValueError:
            continue
        refs.setdefault(account_id, set()).add(ref)
    return refs

def issue_account_token(account, ref):
    # Caller must already have checked ownership; ensure the same supplier
    # is authorized by the existing report-upload API.
    authorized_account(OctoReportIntegration(account=account))
    known = reference_map([account]).get(account.pk, set())
    if known != {ref}:
        raise ValueError("An unambiguous reference from an existing stored Meesho order report is required.")
    token = secrets.token_urlsafe(32)
    OctoReportIntegration.objects.update_or_create(account=account, defaults={
        "token_digest": digest(token), "report_ref": ref, "enabled": True,
        "expires_at": timezone.now() + timedelta(days=90),
    })
    return token

@login_required
@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def octo_integrations(request):
    from main.views import octo_report_account_scope
    is_admin, accounts = octo_report_account_scope(request.user)
    issued_token = ""
    issued_account = None
    feedback = ""
    feedback_error = False
    if request.method == "POST":
        if is_admin:
            return HttpResponseForbidden("Administrators can monitor connections here, not issue supplier credentials.")
        expected = request.session.pop(NONCE, "")
        received = request.POST.get("nonce", "")
        if not isinstance(expected, str) or len(expected) != 43 or not received.isascii() or not secrets.compare_digest(expected, received):
            return HttpResponseBadRequest("Expired or already submitted form. Open Integrations again.")
        account_id = request.POST.get("account_id", "")
        if not account_id.isascii() or not account_id.isdigit() or len(account_id)>19 or not 0<int(account_id)<=9223372036854775807:
            return HttpResponseBadRequest("Invalid account.")
        account = accounts.filter(pk=int(account_id)).first()
        if account is None or not owner_can_manage(request.user, account, is_admin):
            return HttpResponseForbidden("Account unavailable.")
        action = request.POST.get("action", "")
        if action == "revoke":
            OctoReportIntegration.objects.filter(account=account).update(enabled=False)
            return redirect("octo_integrations")
        if action != "issue":
            return HttpResponseBadRequest("Unsupported action.")
        if not account.is_active:
            return HttpResponseForbidden("Account is inactive.")
        refs = reference_map([account]).get(account.pk, set())
        try:
            if len(refs)!=1:
                raise ValueError("Upload a valid Meesho order report first, or contact an administrator if multiple references exist.")
            issued_token = issue_account_token(account, next(iter(refs)))
            issued_account = account
        except (ValueError, PermissionDenied) as exc:
            feedback = str(exc) if isinstance(exc, ValueError) else "Account is unavailable for connection."
            feedback_error = True

    refs = reference_map(accounts)
    integrations = {i.account_id:i for i in OctoReportIntegration.objects.filter(account__in=accounts)}
    now = timezone.now()
    rows = []
    for account in accounts:
        integration = integrations.get(account.pk)
        candidates = refs.get(account.pk, set())
        can_manage = owner_can_manage(request.user, account, is_admin)
        ready = account.is_active and len(candidates)==1 and account.marketplace=="MEESHO"
        live = bool(integration and integration.enabled and integration.expires_at>now and account.is_active)
        if not account.is_active: state = "Account inactive"
        elif account.marketplace!="MEESHO": state = "Not available yet"
        elif live: state = "Connected"
        elif integration and integration.enabled: state = "Expired"
        elif integration: state = "Disconnected"
        else: state = "Not connected"
        rows.append({"account":account, "integration":integration, "state":state,
                     "live":live, "can_manage":can_manage, "ready":ready,
                     "reference":next(iter(candidates)) if len(candidates)==1 else "",
                     "ambiguous":len(candidates)>1})
    history = (OctoReportSync.objects.filter(integration__account__in=accounts)
        .select_related("integration__account__seller","batch").order_by("-created_at","-pk")[:50])
    nonce = secrets.token_urlsafe(32)
    request.session[NONCE] = nonce
    return render(request,"octo/integrations.html",{
        "is_octo_admin":is_admin, "rows":rows, "history":history,
        "issued_token":issued_token, "issued_account":issued_account,
        "nonce":nonce, "feedback":feedback, "feedback_error":feedback_error,
    })
