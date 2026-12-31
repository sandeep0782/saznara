"""Local supervised Ready to Ship -> Shipped transition, not an unattended sync.

A short-lived signed preview binds the operator, pairing, account and exact
item versions. The existing report snapshot and report observation are
unchanged. A new OctoAuditEvent records the browser observation separately.
"""
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timedelta

from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from main.models import (
    MarketplaceAccount, MarketplaceOrder, MarketplaceOrderItem,
    OctoAuditEvent, OctoReportIntegration, OctoSyncLock,
)
from main.octo_connector import authorized_account
from main.services.octo_order_lifecycle import (
    aggregate_order_status, validate_status_transition,
)


SALT = "octo.local.direct-status-review.v1"
MAX_AGE_SECONDS = 300
MAX_CANDIDATES = 20
FIELDS = (
    "pk", "order_id", "order__seller_id", "marketplace_order_item_id",
    "seller_sku", "quantity", "size", "status", "order__updated_at",
    "last_report_generated_at",
)


class ReviewError(ValueError):
    pass


def _iso(value):
    return value.isoformat() if value is not None else None


def _hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _fingerprint(row):
    value = {key: row[key] for key in FIELDS}
    for key in ("order__updated_at", "last_report_generated_at"):
        value[key] = _iso(value[key])
    return _hash(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def _pair_fingerprint(integration):
    # Do not put the connector credential or its stored digest in the ticket.
    return _hash("|".join((integration.token_digest, _iso(integration.expires_at),
                          _iso(integration.updated_at))))


def issue_proposal(*, integration, account, user, orders, database_rows):
    """Create a signed proposal only for unchanged-identity eligible rows."""
    now = timezone.now()
    grouped = defaultdict(list)
    for row in database_rows:
        grouped[row["marketplace_order_item_id"]].append(row)
    candidates = []
    for incoming in orders:
        rows = grouped.get(incoming["marketplace_order_item_id"], [])
        if len(rows) != 1:
            continue
        row = rows[0]
        if (
            row["status"] == "ready_to_ship"
            and row["order__seller_id"] == account.seller_id
            and row["last_report_generated_at"] is not None
            and row["last_report_generated_at"] <= now
            and row["quantity"] == incoming["quantity"]
            and row["seller_sku"].strip() == incoming["seller_sku"]
            and row["size"].strip() == incoming["size"]
        ):
            candidates.append({"pk": row["pk"], "fingerprint": _fingerprint(row)})
    if not candidates or len(candidates) > MAX_CANDIDATES:
        return {"eligible_status_updates": 0, "status_proposal": None}
    if user.pk != account.seller.user_id:
        return {"eligible_status_updates": 0, "status_proposal": None}
    proposal = signing.dumps({
        "account": account.pk, "owner": user.pk,
        "integration": integration.pk, "pair": _pair_fingerprint(integration),
        "observed_at": now.isoformat(),
        "candidates": sorted(candidates, key=lambda item: item["pk"]),
    }, salt=SALT, compress=True)
    return {"eligible_status_updates": len(candidates), "status_proposal": proposal}


def _decode(ticket, actor):
    if (
        not actor or not actor.is_authenticated or not actor.is_active
        or not isinstance(ticket, str) or not 1 <= len(ticket) <= 8000
    ):
        raise ReviewError("Invalid or unauthorized proposal.")
    try:
        plan = signing.loads(ticket, salt=SALT, max_age=MAX_AGE_SECONDS)
        observed = datetime.fromisoformat(plan["observed_at"])
        candidates = plan["candidates"]
        pks = [entry["pk"] for entry in candidates]
        if (
            plan["owner"] != actor.pk or not timezone.is_aware(observed)
            or not 1 <= len(pks) <= MAX_CANDIDATES or len(set(pks)) != len(pks)
            or not all(type(pk) is int and pk > 0 for pk in pks)
            or observed > timezone.now()
            or timezone.now() - observed > timedelta(seconds=MAX_AGE_SECONDS)
        ):
            raise ValueError
    except (signing.BadSignature, KeyError, TypeError, ValueError, AttributeError):
        raise ReviewError("Proposal expired, changed or is not yours. Run a fresh preview.") from None
    return plan, observed


def _current_state(plan, actor, *, locked=False):
    integrations = OctoReportIntegration.objects.select_related(
        "account", "account__seller", "account__seller__user"
    )
    if locked:
        integrations = integrations.select_for_update()
    integration = integrations.filter(
        pk=plan["integration"], account_id=plan["account"],
        enabled=True, expires_at__gt=timezone.now(),
    ).first()
    if integration is None or _pair_fingerprint(integration) != plan["pair"]:
        raise ReviewError("Pairing expired or changed. Run a fresh preview.")
    try:
        account, owner = authorized_account(integration)
    except PermissionDenied:
        raise ReviewError("Account authorization changed.") from None
    if (
        owner.pk != actor.pk or account.seller.user_id != actor.pk
        or account.marketplace != "MEESHO"
    ):
        raise ReviewError("Only the paired seller can confirm this review.")
    pks = [entry["pk"] for entry in plan["candidates"]]
    items = MarketplaceOrderItem.objects.filter(
        pk__in=pks, order__marketplace_account_id=account.pk,
        order__seller_id=account.seller_id,
    ).order_by("pk")
    if locked:
        items = items.select_for_update()
    rows = list(items.values(*FIELDS))
    expected = {entry["pk"]: entry["fingerprint"] for entry in plan["candidates"]}
    if len(rows) != len(expected) or any(
        row["status"] != "ready_to_ship" or
        row["last_report_generated_at"] is None or
        _fingerprint(row) != expected.get(row["pk"])
        for row in rows
    ):
        raise ReviewError("Order data changed or proposal was already applied. Run a fresh preview.")
    return account, rows


def inspect_proposal(ticket, actor):
    plan, observed = _decode(ticket, actor)
    account, rows = _current_state(plan, actor)
    return {
        "account_name": account.account_name, "observed_at": observed,
        "rows": [{"masked_id": "***" + row["marketplace_order_item_id"][-4:],
                  "previous_status": row["status"], "new_status": "shipped",
                  "report_version": row["last_report_generated_at"]}
                 for row in rows],
    }


@transaction.atomic
def apply_proposal(ticket, actor):
    plan, observed = _decode(ticket, actor)
    # Same database account lock used by OCTO report processing. The no-op
    # update also forces a writer lock on SQLite, where SELECT FOR UPDATE is not effective.
    count = MarketplaceAccount.objects.filter(pk=plan["account"], is_active=True).update(
        is_active=F("is_active")
    )
    if count != 1:
        raise ReviewError("Account unavailable.")
    MarketplaceAccount.objects.select_for_update().get(pk=plan["account"])
    account, rows = _current_state(plan, actor, locked=True)
    if OctoSyncLock.objects.filter(account=account, dataset="orders").exists():
        raise ReviewError("Another order synchronization is active. Retry after it completes.")

    # Validate the same canonical lifecycle rules used by report imports.
    affected_orders = set()
    now = timezone.now()
    for row in rows:
        status = validate_status_transition(row["status"], "shipped")
        if status != "shipped":
            raise ReviewError("Order lifecycle rejected the proposed status.")
        evidence = json.dumps({
            "source": "browser_shipped_tab",
            "verified": False,
            "observed_at": _iso(observed),
            "from": row["status"],
            "to": status,
            "report_version": _iso(row["last_report_generated_at"]),
        }, separators=(",", ":"))
        audit = OctoAuditEvent(
            account=account, actor=actor, event_type="browser_status_applied",
            object_type="order_item", object_id=str(row["pk"]), description=evidence,
        )
        audit.full_clean()
        changed = MarketplaceOrderItem.objects.filter(
            pk=row["pk"], order__marketplace_account_id=account.pk,
            status="ready_to_ship",
        ).update(status=status)
        if changed != 1:
            raise ReviewError("Concurrent order update detected. Preview again.")
        audit.save(force_insert=True)
        affected_orders.add(row["order_id"])

    for order_id in sorted(affected_orders):
        order = MarketplaceOrder.objects.select_for_update().get(
            pk=order_id, marketplace_account=account, seller=account.seller
        )
        states = list(MarketplaceOrderItem.objects.filter(order=order).values_list("status", flat=True))
        aggregate = aggregate_order_status(states)
        if order.status != aggregate:
            order.status = aggregate
            order.save(update_fields=["status", "updated_at"])
    return {"updated_items": len(rows), "affected_orders": len(affected_orders),
            "audit_events": len(rows)}
