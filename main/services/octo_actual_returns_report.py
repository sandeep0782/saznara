
from datetime import date

from django.core.paginator import Paginator

from main.models import MarketplaceOrderItem

from main.services.octo_actual_returns import (
    get_actual_returns,
    empty_totals,
)


RETURN_LABELS = {
    "customer_return": "Customer Return",
    "rto": "RTO",
    "cancelled_return": "Cancelled Return",
}


def get_actual_returns_report(accounts, params):

    marketplace = params.get("marketplace", "").strip()
    account_id = params.get("account", "").strip()
    return_type = params.get("return_type", "").strip()
    search = params.get("q", "").strip()[:200]
    date_from = params.get("date_from", "").strip()
    date_to = params.get("date_to", "").strip()

    selected_accounts = accounts
    filter_error = ""

    marketplaces = list(
        accounts.order_by("marketplace")
        .values_list("marketplace", flat=True)
        .distinct()
    )

    try:

        if marketplace:

            if marketplace not in marketplaces:
                raise ValueError("Invalid marketplace.")

            selected_accounts = selected_accounts.filter(
                marketplace=marketplace
            )

        if account_id:

            if (
                not account_id.isascii()
                or not account_id.isdigit()
                or len(account_id) > 19
                or not 0 < int(account_id) <= 9223372036854775807
            ):
                raise ValueError("Invalid account.")

            selected_accounts = selected_accounts.filter(
                pk=int(account_id)
            )

            if not selected_accounts.exists():
                raise ValueError("Account unavailable.")

        if return_type and return_type not in RETURN_LABELS:
            raise ValueError("Invalid return type.")

        start = date.fromisoformat(date_from) if date_from else None
        end = date.fromisoformat(date_to) if date_to else None

        if start and end and start > end:
            raise ValueError("Invalid date range.")

    except (ValueError, OverflowError) as exc:

        filter_error = str(exc)
        selected_accounts = accounts.none()
        start = end = None

    actual = get_actual_returns(
        selected_accounts,
        date_from=start,
        date_to=end,
    )

    items = MarketplaceOrderItem.objects.filter(
        pk__in=actual["by_item"].keys(),
        order__marketplace_account__in=selected_accounts,
    ).select_related(
        "order",
        "order__marketplace_account",
        "internal_sku",
    ).order_by(
        "-order__order_date",
        "-pk",
    )

    rows = []
    matched_ids = []

    for item in items:

        warehouse = actual["by_item"][item.pk]
        order = item.order
        account = order.marketplace_account

        searchable = " ".join([
            order.marketplace_order_id,
            item.marketplace_order_item_id,
            item.marketplace_release_id,
            item.seller_sku,
            item.product_name,
            item.internal_sku.sku if item.internal_sku_id else "",
            " ".join(warehouse["awbs"]),
        ]).casefold()

        if search and search.casefold() not in searchable:
            continue

        matched_ids.append(item.pk)

        for kind, label in RETURN_LABELS.items():

            if return_type and kind != return_type:
                continue

            quantities = warehouse[kind]

            if not quantities["order_lines"]:
                continue

            rows.append({
                "item": item,
                "order": order,
                "account": account,
                "return_type": kind,
                "return_label": label,
                "quantities": quantities,
                "awbs": warehouse["awbs"],
                "receipt_ids": warehouse["receipt_ids"],
            })

    if search:

        actual = get_actual_returns(
            selected_accounts,
            date_from=start,
            date_to=end,
            item_ids=matched_ids,
        )

    totals = (
        actual["by_type"][return_type]
        if return_type in RETURN_LABELS
        else actual["total"]
    )

    marketplace_summary = []

    for name in marketplaces:

        if marketplace and name != marketplace:
            continue

        bucket = actual["by_marketplace"].get(name, {})

        marketplace_summary.append({
            "marketplace": name,
            "customer_return": bucket.get(
                "customer_return", empty_totals()
            )["confirmed"] if return_type in ("", "customer_return") else 0,
            "rto": bucket.get(
                "rto", empty_totals()
            )["confirmed"] if return_type in ("", "rto") else 0,
            "cancelled_return": bucket.get(
                "cancelled_return", empty_totals()
            )["confirmed"] if return_type in ("", "cancelled_return") else 0,
            "total": bucket.get(
                return_type or "total", empty_totals()
            ),
        })

    kpis = [
        ("QC Completed Parcels", totals["parcels"], "primary"),
        ("Orders", totals["orders"], "info"),
        ("Order Lines", totals["order_lines"], "primary"),
        ("Expected Units", totals["expected"], "purple"),
        ("Received Units", totals["received"], "info"),
        ("Confirmed Return Units", totals["confirmed"], "success"),
        ("Good Units", totals["good"], "success"),
        ("Damaged Units", totals["bad"], "danger"),
        ("Wrong Units", totals["wrong"], "danger"),
        ("Missing Units", totals["missing"], "warning"),
        ("Excess Units", totals["excess"], "warning"),
    ]

    filter_params = params.copy()
    filter_params.pop("page", None)

    return {
        "accounts": accounts,
        "marketplaces": marketplaces,
        "return_choices": list(RETURN_LABELS.items()),
        "selected_marketplace": marketplace,
        "selected_account": account_id,
        "selected_return_type": return_type,
        "search": search,
        "date_from": date_from,
        "date_to": date_to,
        "filter_error": filter_error,
        "totals": totals,
        "kpis": kpis,
        "marketplace_summary": marketplace_summary,
        "review_required": actual["review_required"],
        "page_obj": Paginator(rows, 50).get_page(
            params.get("page")
        ),
        "filter_query": filter_params.urlencode(),
    }
