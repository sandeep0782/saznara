from collections import Counter, defaultdict
from decimal import Decimal

from main.models import MarketplaceImportBatch
from main.services.octo_processors import meesho
from main.services.octo_sku_matching import MarketplaceSKUMatcher


def get_dashboard_analytics(accounts, date_from=None, date_to=None):

    orders = {}
    conflicts = set()
    invalid_rows = 0
    duplicate_rows = 0
    recognized_sheets = 0

    batches = MarketplaceImportBatch.objects.filter(
        marketplace_account__in=accounts,
        marketplace_account__marketplace="MEESHO",
        status="completed",
    ).select_related(
        "marketplace_account"
    ).order_by("id")

    for batch in batches:

        sheets = batch.raw_rows.order_by(
            "sheet_index"
        ).values_list(
            "sheet_index", flat=True
        ).distinct()

        for sheet_index in sheets:

            rows = batch.raw_rows.filter(
                sheet_index=sheet_index
            ).order_by("row_number")

            header = rows.first()

            if not header:
                continue

            if not meesho.recognize_order_report(header.row_data):
                continue

            recognized_sheets += 1

            mapping = meesho.get_column_mapping(
                header.row_data
            )

            for row in rows.exclude(pk=header.pk).iterator():

                try:
                    parsed = meesho.parse_order_row(
                        row.row_data,
                        mapping,
                    )
                except meesho.OrderRowValidationError:
                    invalid_rows += 1
                    continue

                key = (
                    batch.marketplace_account_id,
                    parsed["marketplace_order_id"],
                )

                if key in orders:

                    if orders[key] == parsed:
                        duplicate_rows += 1
                    else:
                        conflicts.add(key)

                    continue

                orders[key] = parsed

    statuses = Counter()
    status_values = defaultdict(Decimal)
    monthly_values = defaultdict(Counter)
    marketplace_values = defaultdict(Counter)

    total_listed_value = Decimal("0")
    total_discounted_value = Decimal("0")
    missing_price_orders = 0
    multi_unit_orders = 0
    monthly = defaultdict(Counter)
    marketplaces = defaultdict(Counter)
    sku_matches = Counter()
    seen_skus = set()
    matchers = {}

    total_orders = 0
    total_units = 0
    order_dates = []

    account_map = {
        account.id: account
        for account in accounts
    }

    for key, order in orders.items():

        if key in conflicts:
            continue

        account_id = key[0]
        account = account_map[account_id]
        order_date = order["order_date"]

        if date_from and order_date < date_from:
            continue

        if date_to and order_date > date_to:
            continue

        status = order["status"]
        quantity = order["quantity"]
        month = order_date.strftime("%Y-%m")

        total_orders += 1
        total_units += quantity
        order_dates.append(order_date)

        statuses[status] += 1

        listed = order["supplier_listed_price"]
        discounted = order["supplier_discounted_price"]

        if listed is None or discounted is None:
            missing_price_orders += 1

        if quantity > 1:
            multi_unit_orders += 1

        listed_value = (
            listed if listed is not None else Decimal("0")
        )

        discounted_value = (
            discounted if discounted is not None
            else Decimal("0")
        )

        total_listed_value += listed_value
        total_discounted_value += discounted_value

        status_values[status] += discounted_value

        for value_group in (
            monthly_values[month],
            marketplace_values[account.marketplace],
        ):
            value_group["listed_value"] += listed_value
            value_group["discounted_value"] += discounted_value
            value_group[status + "_value"] += discounted_value

        monthly[month]["orders"] += 1
        monthly[month]["units"] += quantity
        monthly[month][status] += 1

        market = marketplaces[account.marketplace]

        market["orders"] += 1
        market["units"] += quantity
        market[status] += 1

        sku_key = (
            account_id,
            order["seller_sku"],
        )

        if sku_key not in seen_skus:

            seen_skus.add(sku_key)

            if account_id not in matchers:
                matchers[account_id] = MarketplaceSKUMatcher(
                    account
                )

            match = matchers[account_id].match(
                order["seller_sku"]
            )

            sku_matches[match["match_status"]] += 1

    monthly_summary = []

    for month, values in sorted(monthly.items()):

        monthly_summary.append({
            "month": month,
            "listed_value": monthly_values[month]["listed_value"],
            "order_value": monthly_values[month]["discounted_value"],
            "delivered_value": monthly_values[month]["delivered_value"],
            "cancelled_value": monthly_values[month]["cancelled_value"],
            "rto_complete_value": monthly_values[month]["rto_complete_value"],
            "rto_locked_value": monthly_values[month]["rto_locked_value"],
            "rto_ofd_value": monthly_values[month]["rto_ofd_value"],
            "shipped_value": monthly_values[month]["shipped_value"],
            "lost_value": monthly_values[month]["lost_value"],
            "orders": values["orders"],
            "units": values["units"],
            "delivered": values["delivered"],
            "cancelled": values["cancelled"],
            "rto_complete": values["rto_complete"],
            "rto_locked": values["rto_locked"],
            "rto_ofd": values["rto_ofd"],
        })

    marketplace_summary = []

    for marketplace, values in sorted(marketplaces.items()):

        marketplace_summary.append({
            "marketplace": marketplace,
            "listed_value": marketplace_values[marketplace]["listed_value"],
            "order_value": marketplace_values[marketplace]["discounted_value"],
            "delivered_value": marketplace_values[marketplace]["delivered_value"],
            "cancelled_value": marketplace_values[marketplace]["cancelled_value"],
            "rto_complete_value": marketplace_values[marketplace]["rto_complete_value"],
            "rto_locked_value": marketplace_values[marketplace]["rto_locked_value"],
            "rto_ofd_value": marketplace_values[marketplace]["rto_ofd_value"],
            "shipped_value": marketplace_values[marketplace]["shipped_value"],
            "lost_value": marketplace_values[marketplace]["lost_value"],
            "orders": values["orders"],
            "units": values["units"],
            "delivered": values["delivered"],
            "cancelled": values["cancelled"],
            "rto_complete": values["rto_complete"],
            "delivery_rate": round(
                values["delivered"] / values["orders"] * 100,
                2,
            ) if values["orders"] else 0,
        })

    return {
        "total_orders": total_orders,

        "total_listed_value": total_listed_value,
        "total_discounted_value": total_discounted_value,
        "total_discount_value": (
            total_listed_value - total_discounted_value
        ),
        "delivered_value": status_values["delivered"],
        "cancelled_value": status_values["cancelled"],
        "rto_complete_value": status_values["rto_complete"],
        "rto_locked_value": status_values["rto_locked"],
        "rto_ofd_value": status_values["rto_ofd"],
        "shipped_value": status_values["shipped"],
        "lost_value": status_values["lost"],
        "unknown_value": status_values["unknown"],
        "status_values": dict(status_values),
        "missing_price_orders": missing_price_orders,
        "multi_unit_orders": multi_unit_orders,
        "reported_value_basis": "reported_price_column_sum",
        "total_units": total_units,
        "delivered": statuses["delivered"],
        "cancelled": statuses["cancelled"],
        "rto_complete": statuses["rto_complete"],
        "rto_locked": statuses["rto_locked"],
        "rto_ofd": statuses["rto_ofd"],
        "shipped": statuses["shipped"],
        "lost": statuses["lost"],
        "unknown": statuses["unknown"],
        "delivery_rate": round(
            statuses["delivered"] / total_orders * 100,
            2,
        ) if total_orders else 0,
        "cancellation_rate": round(
            statuses["cancelled"] / total_orders * 100,
            2,
        ) if total_orders else 0,
        "rto_complete_rate": round(
            statuses["rto_complete"] / total_orders * 100,
            2,
        ) if total_orders else 0,
        "monthly_summary": monthly_summary,
        "marketplace_summary": marketplace_summary,
        "status_summary": dict(statuses),
        "unique_skus": len(seen_skus),
        "sku_summary": dict(sku_matches),
        "recognized_sheets": recognized_sheets,
        "invalid_rows": invalid_rows,
        "duplicate_rows": duplicate_rows,
        "conflicting_orders": len(conflicts),
        "first_order_date": min(order_dates) if order_dates else None,
        "last_order_date": max(order_dates) if order_dates else None,
    }
