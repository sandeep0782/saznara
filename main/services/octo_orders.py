"""
OCTO combined marketplace orders service.

Uses permanently processed order records.
All queries remain restricted to authorized marketplace accounts.
Does not modify orders, inventory, or financial records.
"""

from datetime import date

from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.utils import timezone

from main.models import (
    MarketplaceAccount,
    MarketplaceOrder,
    MarketplaceOrderItem,
)



from collections import Counter

from main.services.octo_actual_returns import (
    get_actual_returns,
    empty_totals,
)


ACTUAL_STATUS_LABELS = {
    "customer_return": "Confirmed Customer Return",
    "rto_complete": "Confirmed RTO",
    "cancelled_return": "Confirmed Cancelled Return",
    "partial_actual_return": "Partial Actual Return",
    "mixed_actual_return": "Multiple Actual Return Types",
    "not_warehouse_confirmed": "Not Warehouse Confirmed",
}


REPORTED_RETURN_STATUSES = {
    "customer_return",
    "cancelled",
    "rto_initiated",
    "rto_complete",
    "rto_locked",
    "rto_ofd",
    "rto_delivery_failed",
}


def get_actual_order_status(item, warehouse):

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
        return "mixed_actual_return"

    if confirmed_types:

        if warehouse["total"]["confirmed"] < item.quantity:
            return "partial_actual_return"

        return {
            "customer_return": "customer_return",
            "rto": "rto_complete",
            "cancelled_return": "cancelled_return",
        }[confirmed_types[0]]

    if item.status in REPORTED_RETURN_STATUSES:
        return "not_warehouse_confirmed"

    return item.status


def get_combined_orders(accounts, params):
    from main.services.octo_nykaa_financials import aggregate_nykaa_financials
    from main.services.octo_amazon_financials import aggregate_amazon_financials

    marketplace = params.get("marketplace", "").strip()
    account_id = params.get("account", "").strip()
    status = params.get("status", "").strip()
    mapping = params.get("mapping", "").strip()
    search = params.get("q", "").strip()[:200]

    date_from = params.get("date_from", "").strip()
    date_to = params.get("date_to", "").strip()

    marketplace_choices = list(
        MarketplaceAccount._meta.get_field(
            "marketplace"
        ).choices
    )

    status_choices = [
        (value, label)
        for value, label in MarketplaceOrder.Status.choices
        if value not in REPORTED_RETURN_STATUSES
    ]

    status_choices += list(ACTUAL_STATUS_LABELS.items())

    status_labels = dict(status_choices)

    mapping_choices = [
        ("mapped", "Mapped"),
        ("unmapped", "Unmapped"),
    ]

    selected_accounts = accounts
    filter_error = ""

    if marketplace:

        if marketplace not in dict(marketplace_choices):
            filter_error = "Invalid marketplace."

        else:
            selected_accounts = selected_accounts.filter(
                marketplace=marketplace
            )

    if account_id:

        if (
            account_id.isascii()
            and account_id.isdigit()
            and len(account_id) <= 19
            and 0 < int(account_id) <= 9223372036854775807
        ):

            selected_accounts = selected_accounts.filter(
                pk=int(account_id)
            )

            if not selected_accounts.exists():
                filter_error = (
                    "Marketplace account is unavailable "
                    "for the selected filters."
                )

        else:
            filter_error = "Invalid marketplace account."

    if status and status not in dict(status_choices):
        filter_error = "Invalid order item status."

    if mapping and mapping not in dict(mapping_choices):
        filter_error = "Invalid SKU mapping status."

    try:

        start = (
            date.fromisoformat(date_from)
            if date_from else None
        )

        end = (
            date.fromisoformat(date_to)
            if date_to else None
        )

        if start and end and start > end:
            raise ValueError

    except ValueError:

        start = end = None
        filter_error = "Please select a valid date range."

    items = MarketplaceOrderItem.objects.filter(
        order__marketplace_account__in=selected_accounts
    )

    if filter_error:

        items = items.none()

    else:

        if mapping == "mapped":
            items = items.filter(
                internal_sku__isnull=False
            )

        elif mapping == "unmapped":
            items = items.filter(
                internal_sku__isnull=True
            )

        if start:
            items = items.filter(
                order__order_date__date__gte=start
            )

        if end:
            items = items.filter(
                order__order_date__date__lte=end
            )

        if search:

            items = items.filter(
                Q(order__marketplace_order_id__icontains=search)
                | Q(marketplace_order_item_id__icontains=search)
                | Q(marketplace_release_id__icontains=search)
                | Q(seller_sku__icontains=search)
                | Q(internal_sku__sku__icontains=search)
                | Q(product_name__icontains=search)
                | Q(order__packet_id__icontains=search)
            )

    actual = get_actual_returns(
        selected_accounts,
        item_ids=items.order_by().values_list("pk", flat=True),
    )

    actual_status_by_id = {}

    for item in items.only("pk", "status", "quantity").iterator():

        actual_status_by_id[item.pk] = get_actual_order_status(
            item,
            actual["by_item"].get(item.pk),
        )

    if status and not filter_error:

        matching_ids = [
            item_id
            for item_id, actual_status in actual_status_by_id.items()
            if actual_status == status
        ]

        items = items.filter(pk__in=matching_ids)

        actual_status_by_id = {
            item_id: actual_status_by_id[item_id]
            for item_id in matching_ids
        }

        actual = get_actual_returns(
            selected_accounts,
            item_ids=items.order_by().values_list("pk", flat=True),
        )

    totals = items.aggregate(

        total_orders=Count(
            "order_id", distinct=True
        ),

        total_items=Count("pk"),

        total_units=Sum("quantity"),

        mapped_items=Count(
            "pk",
            filter=Q(internal_sku__isnull=False),
        ),

        unmapped_items=Count(
            "pk",
            filter=Q(internal_sku__isnull=True),
        ),

        assumed_quantity_items=Count(
            "pk",
            filter=Q(
                quantity_basis="assumed_one_per_line"
            ),
        ),

    )

    totals["total_units"] = totals["total_units"] or 0

    status_counts = dict(
        Counter(actual_status_by_id.values())
    )

    status_summary = [
        {
            "status": value,
            "label": label,
            "count": status_counts.get(value, 0),
        }
        for value, label in status_choices
    ]

    marketplace_summary = list(
        items.order_by().values(
            "order__marketplace_account__marketplace"
        ).annotate(
            orders=Count(
                "order_id", distinct=True
            ),
            items=Count("pk"),
            units=Sum("quantity"),
            mapped=Count(
                "pk",
                filter=Q(internal_sku__isnull=False),
            ),
            unmapped=Count(
                "pk",
                filter=Q(internal_sku__isnull=True),
            ),
        ).order_by(
            "order__marketplace_account__marketplace"
        )
    )

    for row in marketplace_summary:

        row["marketplace"] = row[
            "order__marketplace_account__marketplace"
        ]

        row["mapping_coverage"] = round(
            row["mapped"] * 100 / row["items"],
            2,
        ) if row["items"] else 0

    for row in marketplace_summary:

        warehouse = actual["by_marketplace"].get(
            row["marketplace"], {}
        )

        row["actual_customer_returns"] = warehouse.get(
            "customer_return", empty_totals()
        )["confirmed"]

        row["actual_rto"] = warehouse.get(
            "rto", empty_totals()
        )["confirmed"]

        row["actual_cancelled_returns"] = warehouse.get(
            "cancelled_return", empty_totals()
        )["confirmed"]

    meesho_totals = items.filter(
        order__marketplace_account__marketplace="MEESHO"
    ).aggregate(
        listed=Sum("supplier_listed_price"),
        discounted=Sum("supplier_discounted_price"),
        missing_prices=Count(
            "pk",
            filter=Q(
                supplier_discounted_price__isnull=True
            ),
        ),
    )

    myntra_totals = items.filter(
        order__marketplace_account__marketplace="MYNTRA"
    ).aggregate(
        mrp=Sum("reported_mrp"),
        final_amount=Sum("reported_final_amount"),
        seller_price=Sum("reported_seller_price"),
        missing_prices=Count(
            "pk",
            filter=Q(
                reported_final_amount__isnull=True
            ),
        ),
    )

    queryset = items.select_related(
        "order",
        "order__marketplace_account",
        "order__marketplace_account__seller",
        "internal_sku",
    ).order_by(
        "-order__order_date",
        "-order_id",
        "-pk",
    )

    page_obj = Paginator(
        queryset, 50
    ).get_page(
        params.get("page")
    )

    page_obj.object_list = list(page_obj.object_list)

    for item in page_obj.object_list:

        warehouse = actual["by_item"].get(item.pk)

        item.actual_status = actual_status_by_id[item.pk]

        item.actual_status_label = status_labels.get(
            item.actual_status,
            item.actual_status,
        )

        item.actual_return = (
            warehouse["total"]
            if warehouse else empty_totals()
        )

    filter_params = params.copy()
    filter_params.pop("page", None)

    total_items = totals["total_items"]

    mapping_coverage = round(
        totals["mapped_items"] * 100 / total_items,
        2,
    ) if total_items else 0

    return {

        **totals,

        "accounts": accounts,

        "marketplace_choices": marketplace_choices,
        "status_choices": status_choices,
        "mapping_choices": mapping_choices,

        "selected_marketplace": marketplace,
        "selected_account": account_id,
        "selected_status": status,
        "selected_mapping": mapping,

        "search": search,
        "date_from": date_from,
        "date_to": date_to,

        "filter_error": filter_error,

        "actual_returns": actual,
        "status_counts": status_counts,
        "status_summary": status_summary,

        "marketplace_summary": marketplace_summary,

        "mapping_coverage": mapping_coverage,

        "meesho_totals": meesho_totals,
        "myntra_totals": myntra_totals,
        "amazon_totals": aggregate_amazon_financials(items),
        "nykaa_totals": aggregate_nykaa_financials(items),

        "page_obj": page_obj,
        "filter_query": filter_params.urlencode(),

    }
