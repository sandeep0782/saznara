from django.db.models import Count, Sum, Q
from django.db.models.functions import TruncMonth

from main.models import MarketplaceOrder, MarketplaceOrderItem


RTO_STATUSES = (
    "rto_initiated",
    "rto_complete",
    "rto_locked",
    "rto_ofd",
    "rto_delivery_failed",
)


def percentage(numerator, denominator):
    return round(numerator / denominator * 100, 2) if denominator else 0


def aggregate_counts(queryset):

    result = queryset.aggregate(
        orders=Count("order_id", distinct=True),
        items=Count("id"),
        units=Sum("quantity", default=0),
        mapped=Count(
            "id",
            filter=Q(internal_sku__isnull=False),
        ),
        unmapped=Count(
            "id",
            filter=Q(internal_sku__isnull=True),
        ),
        assumed_quantity_items=Count(
            "id",
            filter=Q(quantity_basis="assumed_one_per_line"),
        ),
        delivered=Count(
            "id",
            filter=Q(status="delivered"),
        ),
        cancelled=Count(
            "id",
            filter=Q(status="cancelled"),
        ),
        customer_return=Count(
            "id",
            filter=Q(status="customer_return"),
        ),
        rto_items=Count(
            "id",
            filter=Q(status__in=RTO_STATUSES),
        ),
        rto_complete=Count(
            "id",
            filter=Q(status="rto_complete"),
        ),
    )

    result["delivery_rate"] = percentage(
        result["delivered"], result["items"]
    )

    result["cancellation_rate"] = percentage(
        result["cancelled"], result["items"]
    )

    result["rto_rate"] = percentage(
        result["rto_items"], result["items"]
    )

    result["rto_complete_rate"] = percentage(
        result["rto_complete"], result["items"]
    )

    result["customer_return_rate"] = percentage(
        result["customer_return"], result["items"]
    )

    result["mapping_coverage"] = percentage(
        result["mapped"], result["items"]
    )

    return result



def apply_actual_return_counts(result, item_ids, actual):

    item_ids = set(item_ids)

    counts = {
        "customer_return": 0,
        "rto": 0,
        "cancelled_return": 0,
    }

    units = dict(counts)

    for item_id, row in actual["by_item"].items():

        if item_id not in item_ids:
            continue

        for kind in counts:

            confirmed = row[kind]["confirmed"]

            if confirmed > 0:
                counts[kind] += 1
                units[kind] += confirmed

    result["reported_cancelled"] = result.get("cancelled", 0)
    result["reported_customer_return"] = result.get("customer_return", 0)
    result["reported_rto_items"] = result.get("rto_items", 0)

    result["cancelled"] = counts["cancelled_return"]
    result["customer_return"] = counts["customer_return"]
    result["rto_items"] = counts["rto"]
    result["rto_complete"] = counts["rto"]

    result["actual_cancelled_units"] = units["cancelled_return"]
    result["actual_customer_return_units"] = units["customer_return"]
    result["actual_rto_units"] = units["rto"]

    denominator = result.get("items", 0)

    result["cancellation_rate"] = percentage(
        result["cancelled"], denominator
    )

    result["customer_return_rate"] = percentage(
        result["customer_return"], denominator
    )

    result["rto_rate"] = percentage(
        result["rto_items"], denominator
    )

    result["rto_complete_rate"] = result["rto_rate"]

    return result


def aggregate_financials(queryset):
    from main.services.octo_nykaa_financials import aggregate_nykaa_financials
    from main.services.octo_amazon_financials import aggregate_amazon_financials

    meesho = queryset.filter(
        order__marketplace_account__marketplace="MEESHO"
    )

    myntra = queryset.filter(
        order__marketplace_account__marketplace="MYNTRA"
    )

    return {
        "amazon": aggregate_amazon_financials(queryset),
        "nykaa": aggregate_nykaa_financials(queryset),
        "meesho": meesho.aggregate(
            items=Count("id"),
            listed=Sum("supplier_listed_price"),
            discounted=Sum("supplier_discounted_price"),
            missing_listed=Count(
                "id",
                filter=Q(supplier_listed_price__isnull=True),
            ),
            missing_discounted=Count(
                "id",
                filter=Q(supplier_discounted_price__isnull=True),
            ),
        ),
        "myntra": myntra.aggregate(
            items=Count("id"),
            mrp=Sum("reported_mrp"),
            final_amount=Sum("reported_final_amount"),
            seller_price=Sum("reported_seller_price"),
            missing_mrp=Count(
                "id",
                filter=Q(reported_mrp__isnull=True),
            ),
            missing_final_amount=Count(
                "id",
                filter=Q(reported_final_amount__isnull=True),
            ),
            missing_seller_price=Count(
                "id",
                filter=Q(reported_seller_price__isnull=True),
            ),
        ),
    }


def get_combined_dashboard(
    accounts,
    date_from=None,
    date_to=None,
):

    if date_from and date_to and date_from > date_to:
        raise ValueError("Invalid date range.")

    items = MarketplaceOrderItem.objects.filter(
        order__marketplace_account__in=accounts
    )

    if date_from:
        items = items.filter(
            order__order_date__date__gte=date_from
        )

    if date_to:
        items = items.filter(
            order__order_date__date__lte=date_to
        )

    from main.services.octo_actual_returns import get_actual_returns
    from collections import Counter

    actual = get_actual_returns(
        accounts,
        date_from=date_from,
        date_to=date_to,
    )

    totals = apply_actual_return_counts(
        aggregate_counts(items),
        items.values_list("pk", flat=True),
        actual,
    )

    status_counts = Counter()

    for item in items.only("id", "status", "quantity"):

        warehouse = actual["by_item"].get(item.pk)

        confirmed_types = []

        if warehouse:
            confirmed_types = [
                kind
                for kind in (
                    "customer_return",
                    "rto",
                    "cancelled_return",
                )
                if warehouse[kind]["confirmed"] > 0
            ]

        if len(confirmed_types) > 1:

            status = "mixed_actual_return"

        elif confirmed_types:

            kind = confirmed_types[0]

            if warehouse["total"]["confirmed"] < item.quantity:
                status = "partial_actual_return"
            else:
                status = {
                    "customer_return": "customer_return",
                    "rto": "rto_complete",
                    "cancelled_return": "cancelled_return",
                }[kind]

        elif item.status in RTO_STATUSES or item.status in (
            "customer_return",
            "cancelled",
        ):

            status = "not_warehouse_confirmed"

        else:

            status = item.status

        status_counts[status] += 1

    status_counts = dict(status_counts)

    status_labels = dict(MarketplaceOrder.Status.choices)

    status_labels.update({
        "customer_return": "Confirmed Customer Return",
        "rto_complete": "Confirmed RTO",
        "cancelled_return": "Confirmed Cancelled Return",
        "partial_actual_return": "Partial Actual Return",
        "mixed_actual_return": "Multiple Actual Return Types",
        "not_warehouse_confirmed": "Not Warehouse Confirmed",
    })

    status_colors = {
        "created": "#64748b",
        "confirmed": "#0891b2",
        "ready_to_ship": "#06b6d4",
        "shipped": "#2563eb",
        "delivered": "#059669",
        "cancelled": "#dc2626",
        "customer_return": "#7c3aed",
        "rto_initiated": "#f59e0b",
        "rto_complete": "#ea580c",
        "rto_locked": "#d97706",
        "rto_ofd": "#fb923c",
        "rto_delivery_failed": "#b45309",
        "lost": "#991b1b",
        "unknown": "#94a3b8",
        "mixed": "#475569",
    }

    status_summary = [
        {
            "status": status,
            "label": status_labels.get(status, status),
            "count": count,
            "value": count,
            "color": status_colors.get(status, "#94a3b8"),
            "percentage": percentage(count, totals["items"]),
        }
        for status, count in sorted(status_counts.items())
    ]

    marketplace_summary = []

    marketplaces = items.order_by().values_list(
        "order__marketplace_account__marketplace",
        flat=True,
    ).distinct()

    for marketplace in sorted(marketplaces):

        scoped = items.filter(
            order__marketplace_account__marketplace=marketplace
        )

        row = apply_actual_return_counts(
            aggregate_counts(scoped),
            scoped.values_list("pk", flat=True),
            actual,
        )

        row["marketplace"] = marketplace

        row["contribution"] = percentage(
            row["items"], totals["items"]
        )

        marketplace_summary.append(row)

    monthly_summary = []

    monthly = items.annotate(
        month=TruncMonth("order__order_date")
    ).order_by().values("month").annotate(
        orders=Count("order_id", distinct=True),
        items=Count("id"),
        units=Sum("quantity", default=0),
        delivered=Count(
            "id",
            filter=Q(status="delivered"),
        ),
        cancelled=Count(
            "id",
            filter=Q(status="cancelled"),
        ),
        customer_return=Count(
            "id",
            filter=Q(status="customer_return"),
        ),
        rto_items=Count(
            "id",
            filter=Q(status__in=RTO_STATUSES),
        ),
        rto_complete=Count(
            "id",
            filter=Q(status="rto_complete"),
        ),
    ).order_by("month")

    for row in monthly:

        month = row["month"]

        scoped = items.filter(
            order__order_date__year=month.year,
            order__order_date__month=month.month,
        )

        apply_actual_return_counts(
            row,
            scoped.values_list("pk", flat=True),
            actual,
        )

        row["month"] = month.strftime("%Y-%m")
        monthly_summary.append(row)

    company_summary = []

    companies = items.order_by().values(
        "order__marketplace_account__seller_id",
        "order__marketplace_account__seller__company",
    ).distinct()

    for company in companies:

        seller_id = company[
            "order__marketplace_account__seller_id"
        ]

        scoped = items.filter(
            order__marketplace_account__seller_id=seller_id
        )

        row = apply_actual_return_counts(
            aggregate_counts(scoped),
            scoped.values_list("pk", flat=True),
            actual,
        )

        row["seller_id"] = seller_id

        row["company"] = company[
            "order__marketplace_account__seller__company"
        ] or str(seller_id)

        company_summary.append(row)

    company_summary.sort(
        key=lambda row: (row["company"], row["seller_id"])
    )

    top_skus = list(
        items.exclude(
            seller_sku=""
        ).order_by().values(
            "order__marketplace_account_id",
            "order__marketplace_account__marketplace",
            "seller_sku",
        ).annotate(
            items=Count("id"),
            units=Sum("quantity", default=0),
            delivered=Count(
                "id",
                filter=Q(status="delivered"),
            ),
            cancelled=Count(
                "id",
                filter=Q(status="cancelled"),
            ),
            rto_items=Count(
                "id",
                filter=Q(status__in=RTO_STATUSES),
            ),
            customer_return=Count(
                "id",
                filter=Q(status="customer_return"),
            ),
        ).order_by(
            "-units",
            "seller_sku",
            "order__marketplace_account_id",
        )[:20]
    )

    for row in top_skus:

        scoped = items.filter(
            order__marketplace_account_id=(
                row["order__marketplace_account_id"]
            ),
            seller_sku=row["seller_sku"],
        )

        apply_actual_return_counts(
            row,
            scoped.values_list("pk", flat=True),
            actual,
        )

    financials = aggregate_financials(items)

    return {
        **totals,
        "total_orders": totals["orders"],
        "total_items": totals["items"],
        "total_units": totals["units"],
        "mapped_items": totals["mapped"],
        "unmapped_items": totals["unmapped"],
        "status_counts": status_counts,
        "status_summary": status_summary,
        "status_chart": status_summary,
        "marketplace_summary": marketplace_summary,
        "monthly_summary": monthly_summary,
        "company_summary": company_summary,
        "top_skus": top_skus,
        "meesho_totals": financials["meesho"],
        "myntra_totals": financials["myntra"],
        "amazon_totals": financials["amazon"],
        "nykaa_totals": financials["nykaa"],
        "unique_account_skus": items.exclude(
            seller_sku=""
        ).order_by().values(
            "order__marketplace_account_id",
            "seller_sku",
        ).distinct().count(),
        "account_count": accounts.count(),
        "actual_returns": actual,
        "data_source": "processed_orders_and_completed_warehouse_qc",
        "rate_basis": "order_items",
        "financial_basis": "marketplace_reported_values",
    }
