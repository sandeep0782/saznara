import re
import secrets
from datetime import timedelta
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError
from django.http import JsonResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_http_methods
from main.models import OctoReportIntegration
from main.octo_connector import digest, authorized_account
from main.octo_integrations_view import owner_can_manage, reference_map

PAIR_NONCE = "octo_browser_pair_nonce"
EXTENSION_ID = "keobbdcgclcfjicdljelmdjoikdnomkp"

def secure_transport(request):
    host = request.get_host()
    if request.is_secure() and host in {"saznara.com", "saznara.com:443"}:
        return True
    return settings.DEBUG and host == "127.0.0.1:8000" and request.META.get("REMOTE_ADDR") in {"127.0.0.1","::1"}

@never_cache
@require_GET
def octo_connector_identity(request):
    if not secure_transport(request):
        return JsonResponse({"code":"https_required"},status=400)
    match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})",request.headers.get("Authorization",""))
    if not match:
        return JsonResponse({"code":"unauthorized"},status=401)
    integration = OctoReportIntegration.objects.select_related(
        "account","account__seller","account__seller__user"
    ).filter(token_digest=digest(match.group(1)),enabled=True,expires_at__gt=timezone.now()).first()
    if integration is None:
        return JsonResponse({"code":"unauthorized"},status=401)
    try:
        account, user = authorized_account(integration)
    except PermissionDenied:
        return JsonResponse({"code":"account_unavailable"},status=403)
    # Record an actual authorized OCTO verification, not a marketplace API ping.
    verified_at = timezone.now()
    if not OctoReportIntegration.objects.filter(
        pk=integration.pk, token_digest=digest(match.group(1)), enabled=True,
        expires_at__gt=verified_at,
    ).update(last_verified_at=verified_at):
        return JsonResponse({"code": "unauthorized"}, status=401)
    return JsonResponse({"account_id":account.pk,"account_name":account.account_name,
        "seller_account_id":account.seller_account_id,"marketplace":account.marketplace,
        "report_ref":integration.report_ref,"expires_at":integration.expires_at.isoformat()})

def bind_digest(account, token_digest):
    if not re.fullmatch(r"[0-9a-f]{64}",token_digest):
        raise ValueError("Browser authorization data is invalid.")
    authorized_account(OctoReportIntegration(account=account))
    refs=reference_map([account]).get(account.pk,set())
    if len(refs)!=1:
        raise ValueError("Upload a valid original order report first, or contact an administrator to resolve multiple references.")
    OctoReportIntegration.objects.update_or_create(account=account,defaults={
        "token_digest":token_digest,"report_ref":next(iter(refs)),"enabled":True,
        "expires_at":timezone.now()+timedelta(days=90)})

@login_required
@never_cache
@csrf_protect
@require_http_methods(["GET","POST"])
def octo_connector_pair(request):
    from main.views import octo_report_account_scope
    if not secure_transport(request):
        return HttpResponseBadRequest("HTTPS is required outside local development.")
    admin, accounts = octo_report_account_scope(request.user)
    if admin:
        return HttpResponseForbidden("Sign in as the supplier to authorize a browser.")
    accounts=accounts.filter(marketplace="MEESHO",is_active=True)
    if request.method=="POST":
        state=request.session.pop(PAIR_NONCE,{})
        nonce=request.POST.get("nonce","")
        now=timezone.now().timestamp()
        if (not state or now>state.get("expires",0) or not nonce.isascii() or
                not secrets.compare_digest(state.get("nonce",""),nonce)):
            return HttpResponseBadRequest("Pairing request expired. Start again in the connector.")
        pk=request.POST.get("account_id","")
        if not pk.isascii() or not pk.isdigit() or len(pk)>19 or not 0<int(pk)<=9223372036854775807:
            return HttpResponseBadRequest("Invalid account.")
        account=accounts.filter(pk=int(pk)).first()
        if account is None or not owner_can_manage(request.user,account,admin):
            return HttpResponseForbidden("Account unavailable.")
        if request.POST.get("confirm")!="yes":
            return HttpResponseBadRequest("Explicit authorization is required.")
        try:
            bind_digest(account,request.POST.get("credential_digest",""))
        except (ValueError,PermissionDenied):
            return HttpResponseBadRequest("Connection could not be authorized. Ensure your account has a valid stored Meesho order report, then start again.")
        except IntegrityError:
            return HttpResponseBadRequest("Connection could not be authorized. Start again in the connector.")
        return render(request,"octo/connector_pair.html",{"connected":True,"selected_account":account})
    refs=reference_map(accounts)
    eligible=[a for a in accounts if len(refs.get(a.pk,set()))==1 and owner_can_manage(request.user,a,admin)]
    nonce=secrets.token_urlsafe(32)
    request.session[PAIR_NONCE]={"nonce":nonce,"expires":timezone.now().timestamp()+600}
    return render(request,"octo/connector_pair.html",{"accounts":eligible,"nonce":nonce,"extension_id":EXTENSION_ID})
