"""Version-controlled OCTO order item updates."""

from main.services.octo_order_lifecycle import (
    OrderLifecycleError,
    validate_status_transition,
)


class OrderUpdateError(ValueError):
    """An order update requires manual review."""


UPDATABLE_FIELDS = (
    "reported_status",
    "product_name",
    "marketplace_catalog_id",
    "marketplace_release_id",
    "size",
    "reported_mrp",
    "reported_final_amount",
    "reported_seller_price",
    "supplier_listed_price",
    "supplier_discounted_price",
)


def update_existing_order_item(
    existing,
    incoming,
    report_generated_at,
):
    """Apply a newer marketplace snapshot to an existing item.

    Caller must hold the marketplace account transaction lock.
    Original raw rows and observations are not modified.
    """

    if report_generated_at is None:
        raise OrderUpdateError(
            "Report generation timestamp is required."
        )

    if (
        existing.marketplace_order_item_id
        != incoming.marketplace_order_item_id
    ):
        raise OrderUpdateError("Order item identity mismatch.")

    if existing.seller_sku != incoming.seller_sku:
        raise OrderUpdateError(
            f"Seller SKU changed for item "
            f"{existing.marketplace_order_item_id}. "
            "Manual review required."
        )

    if existing.quantity != incoming.quantity:
        raise OrderUpdateError(
            f"Quantity changed for item "
            f"{existing.marketplace_order_item_id}. "
            "Manual review required."
        )

    previous_version = existing.last_report_generated_at

    if previous_version is None:
        raise OrderUpdateError(
            "Existing order item has an unknown report version. "
            "Historical version review is required."
        )

    if report_generated_at < previous_version:
        raise OrderUpdateError(
            "Incoming report is older than the existing order item."
        )

    if report_generated_at == previous_version:
        if existing.raw_data != incoming.raw_data:
            raise OrderUpdateError(
                "Conflicting order data for the same report version."
            )

        return {
            "updated": False,
            "changed_fields": [],
        }

    try:
        new_status = validate_status_transition(
            existing.status,
            incoming.status,
        )
    except OrderLifecycleError as exc:
        raise OrderUpdateError(str(exc)) from exc

    changed_fields = []

    def assign(field, value):
        if getattr(existing, field) != value:
            setattr(existing, field, value)
            changed_fields.append(field)

    assign("status", new_status)

    for field in UPDATABLE_FIELDS:
        value = getattr(incoming, field)

        if value is not None and value != "":
            assign(field, value)

    # Preserve price basis consistency.

    incoming_basis = incoming.reported_price_basis

    if incoming_basis not in (None, "", "unknown"):
        if existing.reported_price_basis not in (
            None, "", "unknown", incoming_basis
        ):
            raise OrderUpdateError(
                "Reported price basis changed. "
                "Manual review required."
            )

        assign("reported_price_basis", incoming_basis)

    # Preserve reported quantity confidence.

    if incoming.quantity_basis == "reported":
        assign("quantity_basis", "reported")

    # Merge lifecycle dates without erasing historical values.

    lifecycle = dict(existing.lifecycle_dates or {})

    for key, value in (incoming.lifecycle_dates or {}).items():
        if value is not None and value != "":
            if key in lifecycle and lifecycle[key] not in (
                None, "", value
            ):
                raise OrderUpdateError(
                    f"Lifecycle date changed: {key}. "
                    "Manual review required."
                )

            lifecycle[key] = value

    assign("lifecycle_dates", lifecycle)

    # Store the latest parsed marketplace snapshot.

    assign("raw_data", incoming.raw_data)

    business_fields = list(changed_fields)

    # Advance the version even if business data is unchanged.

    assign(
        "last_report_generated_at",
        report_generated_at,
    )

    if changed_fields:
        existing.full_clean(
            validate_unique=False,
            validate_constraints=False,
        )

        existing.save(update_fields=changed_fields)

    return {
        "updated": bool(business_fields),
        "changed_fields": business_fields,
    }
