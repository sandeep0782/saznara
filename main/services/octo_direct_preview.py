"""Strict read-only comparison of visible Meesho Shipped rows."""
from collections import defaultdict


class PreviewError(ValueError):
    pass


def _text(value, limit, *, blank=False):
    if not isinstance(value, str):
        raise PreviewError("invalid_text")
    value = value.strip()
    if (not value and not blank) or len(value) > limit:
        raise PreviewError("invalid_text")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise PreviewError("invalid_text")
    return value


def validate_preview(payload, *, seller_account_id):
    """Return validated records; never trust a client-supplied local account id."""
    if not isinstance(payload, dict) or set(payload) != {
        "marketplace", "seller_account_id", "observed_tab", "orders"
    }:
        raise PreviewError("invalid_payload")
    if payload["marketplace"] != "MEESHO":
        raise PreviewError("marketplace_mismatch")
    if payload["seller_account_id"] != seller_account_id:
        raise PreviewError("seller_account_mismatch")
    if payload["observed_tab"] != "Shipped":
        raise PreviewError("unsupported_observed_tab")
    orders = payload["orders"]
    if not isinstance(orders, list) or not 1 <= len(orders) <= 100:
        raise PreviewError("invalid_row_count")
    clean = []
    seen = set()
    for row in orders:
        if not isinstance(row, dict) or set(row) != {
            "marketplace_order_item_id", "seller_sku", "quantity", "size"
        }:
            raise PreviewError("invalid_row")
        order_id = _text(row["marketplace_order_item_id"], 200)
        if order_id in seen:
            raise PreviewError("duplicate_order_id")
        seen.add(order_id)
        quantity = row["quantity"]
        if type(quantity) is not int or not 1 <= quantity <= 2147483647:
            raise PreviewError("invalid_quantity")
        clean.append({
            "marketplace_order_item_id": order_id,
            "seller_sku": _text(row["seller_sku"], 200, blank=True),
            "quantity": quantity,
            "size": _text(row["size"], 100, blank=True),
        })
    return clean


def compare_preview(orders, database_rows):
    """Compare by exact item ID; never update or insert anything."""
    grouped = defaultdict(list)
    for row in database_rows:
        grouped[row["marketplace_order_item_id"]].append(row)
    result = {
        "records_received": len(orders),
        "matched": 0,
        "not_found": 0,
        "ambiguous": 0,
        "quantity_differences": 0,
        "sku_differences": 0,
        "size_differences": 0,
        "status_differences": 0,
        "all_fields_match": 0,
        "order_records_written": 0,
    }
    for incoming in orders:
        existing = grouped.get(incoming["marketplace_order_item_id"], [])
        if not existing:
            result["not_found"] += 1
            continue
        if len(existing) != 1:
            result["ambiguous"] += 1
            continue
        result["matched"] += 1
        original = existing[0]
        differences = (
            original["quantity"] != incoming["quantity"],
            original["seller_sku"].strip() != incoming["seller_sku"],
            original["size"].strip() != incoming["size"],
            original["status"] != "shipped",
        )
        for key, differs in zip(
            ("quantity_differences", "sku_differences",
             "size_differences", "status_differences"), differences
        ):
            result[key] += int(differs)
        result["all_fields_match"] += int(not any(differences))
    return result
