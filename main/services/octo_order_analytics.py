"""Read-only order analytics for the existing tenant-scoped dashboard."""
from django.db.models import Count, Sum, Q
from django.db.models.functions import TruncDate

RTO = ("rto_initiated", "rto_complete", "rto_locked", "rto_ofd", "rto_delivery_failed")

def order_dashboard_analytics(items, total_units, status_cards):
    attach_status_values(items, status_cards)
    status = {card["label"]: card["units"] for card in status_cards}
    rates = [
        {"label": label, "units": status.get(label, 0),
         "rate": round(100 * status.get(label, 0) / total_units, 1) if total_units else 0}
        for label in ("Delivered", "Cancelled", "RTO")
    ]
    values_by_label = {card["label"]: card for card in status_cards}

    for rate in rates:
        card = values_by_label.get(rate["label"], {})
        rate.update(
            reported_value=card.get("reported_value"),
            value_available=card.get("value_available", False),
            value_partial=card.get("value_partial", False),
        )

    daily = list(items.order_by().annotate(day=TruncDate("order__order_date"))
        .values("day").annotate(
            orders=Count("order_id", distinct=True),
            units=Sum("quantity", default=0),
            delivered=Sum("quantity", filter=Q(status="delivered"), default=0),
            cancelled=Sum("quantity", filter=Q(status="cancelled"), default=0),
            rto=Sum("quantity", filter=Q(status__in=RTO), default=0),
        ).order_by("-day")[:14])
    skus = list(items.order_by().exclude(seller_sku="").exclude(seller_sku__isnull=True)
        .values("order__marketplace_account_id", "order__marketplace_account__marketplace",
                "order__marketplace_account__account_name", "seller_sku")
        .annotate(units=Sum("quantity", default=0),
                  delivered=Sum("quantity", filter=Q(status="delivered"), default=0))
        .order_by("-delivered", "-units", "seller_sku", "order__marketplace_account_id")[:10])
    return {"order_rates": rates, "order_daily": daily, "order_top_skus": skus}


def attach_status_values(items, cards):
    """Show only eligible reported Meesho value; do not invent missing prices."""
    from decimal import Decimal

    groups = {
        "Pending": ("created", "confirmed"),
        "Ready to Ship": ("ready_to_ship",),
        "Shipped": ("shipped",),
        "Delivered": ("delivered",),
        "Cancelled": ("cancelled",),
        "RTO": RTO,
        "Customer Return": ("customer_return",),
        "Lost": ("lost",),
    }
    known = {status for group in groups.values() for status in group}
    all_counts = {
        row["status"]: row["lines"]
        for row in items.order_by().values("status").annotate(lines=Count("pk"))
    }
    priced = items.filter(
        order__marketplace_account__marketplace="MEESHO",
        quantity=1,
        order__currency__iexact="INR",
        supplier_discounted_price__isnull=False,
        supplier_discounted_price__gte=0,
    )
    values = {
        row["status"]: (row["lines"], row["amount"])
        for row in priced.order_by().values("status").annotate(
            lines=Count("pk"), amount=Sum("supplier_discounted_price", default=0)
        )
    }
    for card in cards:
        label = card["label"]
        statuses = groups.get(label, tuple(s for s in all_counts if s not in known))
        total = sum(all_counts.get(status, 0) for status in statuses)
        eligible = sum(values.get(status, (0, Decimal("0")))[0] for status in statuses)
        amount = sum((values.get(status, (0, Decimal("0")))[1] for status in statuses), Decimal("0"))
        card.update(
            reported_value=amount,
            value_available=bool(eligible or (total == 0 and values)),
            value_partial=0 < eligible < total,
            value_missing=bool(total and not eligible),
        )
    return cards
