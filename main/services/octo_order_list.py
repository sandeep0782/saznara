from datetime import date

from django.core.paginator import Paginator
from django.db.models import Count, Sum, Q

from main.models import (
    MarketplaceAccount,
    MarketplaceOrder,
    MarketplaceOrderItem,
)


def get_order_list(accounts, params):

    company = params.get("company", "").strip()
    marketplace = params.get("marketplace", "").strip()
    account_id = params.get("account", "").strip()
    status = params.get("status", "").strip()
    mapping = params.get("mapping", "").strip()
    search = params.get("q", "").strip()[:200]
    date_from = params.get("date_from", "").strip()
    date_to = params.get("date_to", "").strip()

    company_options = list(
        accounts.order_by("seller__company", "seller_id")
        .values("seller_id", "seller__company")
        .distinct()
    )

    marketplace_choices = list(
        MarketplaceAccount.Marketplace.choices
    )

    status_choices = list(
        MarketplaceOrder.Status.choices
    )

    mapping_choices = [
        ("mapped", "Mapped"),
        ("unmapped", "Unmapped"),
    ]

    selected_accounts = accounts
    filter_error = ""

    def parse_id(value):
        if (
            not value.isascii()
            or not value.isdigit()
            or len(value) > 19
        ):
            raise ValueError("Invalid account or company.")

        number = int(value)

        if not 0 < number <= 9223372036854775807:
            raise ValueError("Invalid account or company.")

        return number

    try:

        if company:
            selected_accounts = selected_accounts.filter(
                seller_id=parse_id(company)
            )

            if not selected_accounts.exists():
                raise ValueError("Company unavailable.")

        if marketplace:
            if marketplace not in dict(marketplace_choices):
                raise ValueError("Invalid marketplace.")

            selected_accounts = selected_accounts.filter(
                marketplace=marketplace
            )

        if account_id:
            selected_accounts = selected_accounts.filter(
                pk=parse_id(account_id)
            )

            if not selected_accounts.exists():
                raise ValueError("Account unavailable.")

        if status and status not in dict(status_choices):
            raise ValueError("Invalid order status.")

        if mapping and mapping not in dict(mapping_choices):
            raise ValueError("Invalid mapping status.")

        start = date.fromisoformat(date_from) if date_from else None
        end = date.fromisoformat(date_to) if date_to else None

        if start and end and start > end:
            raise ValueError("Invalid date range.")

    except (ValueError, OverflowError) as exc:
        filter_error = str(exc)
        selected_accounts = accounts.none()
        start = end = None

    items = MarketplaceOrderItem.objects.filter(
        order__marketplace_account__in=selected_accounts
    )

    if status and not filter_error:
        items = items.filter(status=status)

    if mapping == "mapped":
        items = items.filter(internal_sku__isnull=False)

    elif mapping == "unmapped":
        items = items.filter(internal_sku__isnull=True)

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

    totals = items.aggregate(
        total_orders=Count("order_id", distinct=True),
        total_items=Count("pk"),
        total_units=Sum("quantity"),
        assumed_quantity_items=Count(
            "pk",
            filter=Q(quantity_basis="assumed_one_per_line"),
        ),
    )

    totals["total_units"] = totals["total_units"] or 0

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

    page_obj = Paginator(queryset, 50).get_page(
        params.get("page")
    )

    filter_params = params.copy()
    filter_params.pop("page", None)

    return {
        **totals,
        "accounts": accounts.select_related("seller"),
        "company_options": company_options,
        "marketplace_choices": marketplace_choices,
        "status_choices": status_choices,
        "mapping_choices": mapping_choices,
        "selected_company": company,
        "selected_marketplace": marketplace,
        "selected_account": account_id,
        "selected_status": status,
        "selected_mapping": mapping,
        "search": search,
        "date_from": date_from,
        "date_to": date_to,
        "filter_error": filter_error,
        "page_obj": page_obj,
        "filter_query": filter_params.urlencode(),
    }
