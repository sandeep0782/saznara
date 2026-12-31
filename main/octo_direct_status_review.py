"""Separate authenticated Django confirmation for the local status pilot."""
import logging

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.http import HttpResponseForbidden
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods

from main.services.octo_direct_status_review import (
    ReviewError, apply_proposal, inspect_proposal,
)
from main.services.octo_order_lifecycle import OrderLifecycleError


@never_cache
@require_http_methods(["GET", "POST"])
@csrf_protect
@login_required
def octo_direct_status_review(request):
    if (
        not settings.DEBUG or request.get_host() != "127.0.0.1:8000"
        or request.META.get("REMOTE_ADDR") not in {"127.0.0.1", "::1"}
    ):
        return HttpResponseForbidden("Local preview only.")
    ticket = (request.POST if request.method == "POST" else request.GET).get("proposal", "")
    context = {}
    code = 200
    try:
        if request.method == "POST":
            if request.POST.get("confirm") != "yes":
                raise ReviewError("Explicit confirmation is required.")
            context["result"] = apply_proposal(ticket, request.user)
        else:
            context["review"] = inspect_proposal(ticket, request.user)
            context["proposal"] = ticket
    except ReviewError as exc:
        context["error"] = str(exc)
        code = 409
    except (ValidationError, DatabaseError, OrderLifecycleError) as exc:
        logging.getLogger(__name__).error("OCTO local status review rejected: %s", type(exc).__name__)
        context["error"] = "Update rejected; transaction rolled back. Run a fresh preview and check Django logs."
        code = 409
    response = render(request, "octo/direct_status_review.html", context, status=code)
    response["Referrer-Policy"] = "no-referrer"
    return response
