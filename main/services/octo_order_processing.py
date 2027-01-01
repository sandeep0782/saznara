
"""
OCTO marketplace order processing service.

Initial implementation: read-only processing preview.
Original reports and raw rows must never be modified.
"""

from collections import Counter
from datetime import datetime, time
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.utils import timezone

from main.models import (
    MarketplaceImportBatch,
    MarketplaceOrder,
    MarketplaceOrderItem,
    MarketplaceOrderObservation,
)

from main.services.octo_order_lifecycle import (
    aggregate_order_status,
    validate_status_transition,
)

from main.services.octo_order_updates import (
    OrderUpdateError,
    update_existing_order_item,
)

from main.services.octo_report_version import (
    get_latest_order_report,
    format_report_timestamp,
)

from main.services.octo_sku_matching import (
    MarketplaceSKUMatcher,
)

from main.services.octo_processors import meesho, myntra, flipkart


from main.services.octo_processors import amazon

from main.services.octo_processors import nykaa

PROCESSORS = {
    "MEESHO": meesho,
    "MYNTRA": myntra,
    "FLIPKART": flipkart,
    "AMAZON": amazon,
    "NYKAA": nykaa,
}


class OrderProcessingError(ValueError):
    pass


def get_processor(marketplace):

    processor = PROCESSORS.get(marketplace)

    if processor is None:
        raise OrderProcessingError(
            f"No order processor configured for {marketplace}."
        )

    return processor


def serialize_value(value):

    if isinstance(value, Decimal):
        return str(value)

    if hasattr(value, "isoformat"):
        return value.isoformat()

    return value


def build_order_objects(account, parsed, match):

    order_date = timezone.make_aware(
        datetime.combine(
            parsed["order_date"],
            time.min,
        ),
        timezone.get_default_timezone(),
    )

    order = MarketplaceOrder(
        seller_id=account.seller_id,
        marketplace_account=account,
        marketplace_order_id=parsed[
            "marketplace_order_id"
        ],
        order_date=order_date,
        status=parsed["status"],
        order_source=parsed["order_source"],
        customer_state=parsed["customer_state"],
        packet_id=parsed["packet_id"],
        credit_reason=parsed["credit_reason"],
        currency=parsed["currency"],
    )

    item = MarketplaceOrderItem(
        order=order,
        marketplace_order_item_id=parsed[
            "marketplace_order_item_id"
        ],
        seller_sku=parsed["seller_sku"],
        product_name=parsed["product_name"],
        marketplace_catalog_id=parsed[
            "marketplace_catalog_id"
        ],
        size=parsed["size"],
        quantity=parsed["quantity"],

        status=parsed["status"],

        reported_status=parsed["credit_reason"],

        marketplace_release_id=parsed.get(
            "order_release_id", ""
        ),

        quantity_basis=parsed.get(
            "quantity_basis", "reported"
        ),

        reported_mrp=parsed.get(
            "reported_mrp"
        ),

        reported_final_amount=parsed.get(
            "reported_final_amount"
        ),

        reported_seller_price=parsed.get(
            "reported_seller_price"
        ),

        lifecycle_dates=parsed.get(
            "lifecycle_dates", {}
        ),
        supplier_listed_price=parsed[
            "supplier_listed_price"
        ],
        supplier_discounted_price=parsed[
            "supplier_discounted_price"
        ],
        reported_price_basis=parsed[
            "reported_price_basis"
        ],
        internal_sku_id=match["internal_sku_id"],
        unit_selling_price=None,
        unit_purchase_cost=None,
        tax_amount=None,
        discount_amount=None,
        raw_data={
            key: serialize_value(value)
            for key, value in parsed.items()
        },
    )

    order.full_clean(
        validate_unique=False,
        validate_constraints=False,
    )

    item.full_clean(
        exclude=["order"],
        validate_unique=False,
        validate_constraints=False,
    )

    return order, item


def preview_order_processing(batch_id):

    batch = MarketplaceImportBatch.objects.select_related(
        "marketplace_account",
        "marketplace_account__seller",
    ).get(pk=batch_id)

    account = batch.marketplace_account

    if batch.report_type != "orders":
        raise OrderProcessingError(
            "Selected report is not an order report."
        )

    if batch.status != "completed":
        raise OrderProcessingError(
            "Raw report import is not completed."
        )

    if not account.is_active:
        raise OrderProcessingError(
            "Marketplace account is inactive."
        )

    processor = get_processor(account.marketplace)

    matcher = MarketplaceSKUMatcher(account)

    summary = {
        "batch_id": batch.id,
        "account_id": account.id,
        "marketplace": account.marketplace,
        "processor": processor.PROCESSOR_NAME,
        "processor_version": processor.PROCESSOR_VERSION,
        "dry_run": True,
        "recognized_sheets": 0,
        "ignored_sheets": [],
        "total_rows": 0,
        "valid_rows": 0,
        "failed_rows": 0,
        "reported_units": 0,
        "new_orders": 0,
        "existing_orders": 0,
        "duplicate_rows": 0,
        "unique_orders": 0,
        "unique_order_items": 0,
        "new_items": 0,
        "existing_items": 0,
        "multi_item_orders": 0,
        "conflicting_rows": 0,
        "already_observed_rows": 0,
        "errors": [],
    }

    statuses = Counter()
    sku_matches = Counter()
    seen_orders = set()
    seen_items = {}
    order_item_counts = Counter()

    existing_items = set(
        MarketplaceOrderItem.objects.filter(
            order__marketplace_account=account
        ).values_list(
            "order__marketplace_order_id",
            "marketplace_order_item_id",
        )
    )

    existing_orders = set(
        MarketplaceOrder.objects.filter(
            marketplace_account=account
        ).values_list(
            "marketplace_order_id",
            flat=True,
        )
    )

    observed_rows = set(
        MarketplaceOrderObservation.objects.filter(
            raw_row__import_batch=batch
        ).values_list(
            "raw_row_id",
            flat=True,
        )
    )

    sheets = list(
        batch.raw_rows.order_by(
            "sheet_index"
        ).values_list(
            "sheet_index",
            flat=True,
        ).distinct()
    )

    for sheet_index in sheets:

        rows = batch.raw_rows.filter(
            sheet_index=sheet_index
        ).order_by("row_number")

        header = rows.first()

        if not header:
            continue

        if not processor.recognize_order_report(
            header.row_data
        ):

            summary["ignored_sheets"].append(
                header.sheet_name
            )

            continue

        summary["recognized_sheets"] += 1

        mapping = processor.get_column_mapping(
            header.row_data
        )

        for row in rows.exclude(
            pk=header.pk
        ).iterator():

            summary["total_rows"] += 1

            try:

                parsed = processor.parse_order_row(
                    row.row_data,
                    mapping,
                )

                if account.marketplace in {"MYNTRA", "NYKAA"}:

                    if parsed["marketplace_seller_id"] != (
                        account.seller_account_id
                    ):
                        raise processor.OrderRowValidationError(
                            "Report seller ID does not match account."
                        )

                match = matcher.match(
                    parsed["seller_sku"]
                )

                order, item = build_order_objects(
                    account,
                    parsed,
                    match,
                )

            except (
                processor.OrderRowValidationError,
                ValidationError,
            ) as exc:

                summary["failed_rows"] += 1

                summary["errors"].append({
                    "sheet": row.sheet_name,
                    "row": row.row_number,
                    "error": str(exc),
                })

                continue

            order_id = order.marketplace_order_id

            summary["valid_rows"] += 1
            summary["reported_units"] += item.quantity

            statuses[order.status] += 1
            sku_matches[match["match_status"]] += 1

            if row.pk in observed_rows:
                summary["already_observed_rows"] += 1

            item_key = (
                order_id,
                item.marketplace_order_item_id,
            )

            if item_key in seen_items:

                if seen_items[item_key] == parsed:
                    summary["duplicate_rows"] += 1

                else:
                    summary["conflicting_rows"] += 1
                    summary["failed_rows"] += 1
                    summary["valid_rows"] -= 1
                    summary["reported_units"] -= item.quantity

                    statuses[order.status] -= 1
                    sku_matches[match["match_status"]] -= 1

                    summary["errors"].append({
                        "sheet": row.sheet_name,
                        "row": row.row_number,
                        "error": (
                            "Conflicting duplicate order item: "
                            f"{item_key}"
                        ),
                    })

                continue

            seen_items[item_key] = parsed
            order_item_counts[order_id] += 1

            if item_key in existing_items:
                summary["existing_items"] += 1
            else:
                summary["new_items"] += 1

            if order_id not in seen_orders:

                if order_id in existing_orders:
                    summary["existing_orders"] += 1
                else:
                    summary["new_orders"] += 1

                seen_orders.add(order_id)

    if not summary["recognized_sheets"]:
        raise OrderProcessingError(
            "No supported order report sheets found."
        )

    summary["unique_orders"] = len(seen_orders)
    summary["unique_order_items"] = len(seen_items)

    summary["multi_item_orders"] = sum(
        1 for count in order_item_counts.values()
        if count > 1
    )

    summary["statuses"] = dict(statuses)
    summary["sku_matches"] = dict(sku_matches)

    return summary


# ============================================================
# Permanent order processing
# ============================================================

def process_order_reports(account_id, batch_ids, processed_by):

    from django.db import transaction
    from django.db.models import F
    from main.models import (
        MarketplaceAccount,
        MarketplaceProcessingRun,
    )

    if (
        not processed_by
        or not processed_by.is_authenticated
        or not processed_by.is_active
    ):
        raise OrderProcessingError(
            "An active authenticated user is required."
        )

    batch_ids = sorted(set(batch_ids))

    if not batch_ids:
        raise OrderProcessingError("No reports selected.")

    with transaction.atomic():

        MarketplaceAccount.objects.filter(
            pk=account_id
        ).update(
            is_active=F("is_active")
        )

        account = MarketplaceAccount.objects.select_for_update().get(
            pk=account_id
        )

        if not account.is_active:
            raise OrderProcessingError("Account is inactive.")

        is_admin = (
            processed_by.is_superuser
            or processed_by.groups.filter(name="Admin").exists()
        )

        if not is_admin:
            from main.models import Profile

            authorized = Profile.objects.filter(
                pk=account.seller_id,
                user=processed_by,
                user_role="Supplier",
                is_active=True,
                is_approved=True,
                user__is_active=True,
            ).exists()

            if not authorized:
                raise OrderProcessingError(
                    "You are not authorized to process reports for this account."
                )






        processor = get_processor(account.marketplace)
        matcher = MarketplaceSKUMatcher(account)

        batches = list(
            MarketplaceImportBatch.objects.select_for_update()
            .filter(
                pk__in=batch_ids,
                marketplace_account=account,
                status="completed",
            ).order_by("id")
        )

        if len(batches) != len(batch_ids):
            raise OrderProcessingError(
                "Invalid, incomplete or out-of-scope report."
            )

        pending_batches = []

        for batch in batches:

            if batch.report_type != "orders":
                raise OrderProcessingError(
                    f"Report {batch.pk} is not an order report."
                )

            if batch.processing_runs.filter(
                status="completed"
            ).exists():
                continue

            pending_batches.append(batch)

        if not pending_batches:
            return {
                "created_orders": 0,
                "created_items": 0,
                "updated_items": 0,
                "processing_runs": 0,
                "already_processed_reports": len(batches),
            }

        if MarketplaceImportBatch.objects.filter(
            marketplace_account=account,
            report_type="orders",
            status="completed",
            report_generated_at__isnull=True,
        ).exists():
            raise OrderProcessingError(
                "Historical report versions require review "
                "before processing new order reports."
            )

        latest = get_latest_order_report(account.pk)

        if latest is None:
            raise OrderProcessingError(
                "No valid order report version is available."
            )

        for batch in pending_batches:

            if batch.report_generated_at is None:
                raise OrderProcessingError(
                    f"Report #{batch.pk} has an unknown version."
                )

            latest = get_latest_order_report(
                account.pk, batch.period_start, batch.period_end
            )
            if latest is None:
                raise OrderProcessingError("No valid order report version is available.")
            if batch.pk != latest.pk:
                raise OrderProcessingError(
                    f"Report #{batch.pk} is not the latest "
                    "accepted Order Report. "
                    f"Latest report: #{latest.pk}, "
                    f"{format_report_timestamp(latest.report_generated_at)}."
                )

        batches = pending_batches

        candidates = []
        seen = {}
        order_headers = {}
        order_statuses = {}
        order_packets = {}
        batch_counts = Counter()

        # Validate all reports before saving anything.

        for batch in batches:

            if batch.report_type != "orders":
                raise OrderProcessingError(
                    f"Report {batch.pk} is not an order report."
                )

            recognized = 0

            sheets = list(
                batch.raw_rows.order_by("sheet_index")
                .values_list("sheet_index", flat=True)
                .distinct()
            )

            for sheet_index in sheets:

                rows = batch.raw_rows.filter(
                    sheet_index=sheet_index
                ).order_by("row_number")

                header = rows.first()

                if not header:
                    continue

                if not processor.recognize_order_report(
                    header.row_data
                ):
                    continue

                recognized += 1

                mapping = processor.get_column_mapping(
                    header.row_data
                )

                for raw in rows.exclude(
                    pk=header.pk
                ).iterator():

                    parsed = processor.parse_order_row(
                        raw.row_data, mapping
                    )

                    order_id = parsed["marketplace_order_id"]

                    item_key = (
                        order_id,
                        parsed["marketplace_order_item_id"],
                    )

                    if account.marketplace in {"MYNTRA", "NYKAA"}:
                        if parsed["marketplace_seller_id"] != (
                            account.seller_account_id
                        ):
                            raise OrderProcessingError(
                                "Report seller ID mismatch."
                            )

                    if item_key in seen:
                        if seen[item_key] != parsed:
                            raise OrderProcessingError(
                                f"Conflicting reports for item {item_key}."
                            )
                    else:
                        seen[item_key] = parsed

                    header_key = (
                        parsed["order_date"],
                        parsed["currency"],
                        parsed["customer_state"],
                        parsed["order_source"],
                    )

                    if order_id in order_headers:
                        if order_headers[order_id] != header_key:
                            raise OrderProcessingError(
                                f"Conflicting order header: {order_id}."
                            )
                    else:
                        order_headers[order_id] = header_key

                    order_statuses.setdefault(
                        order_id, set()
                    ).add(parsed["status"])

                    order_packets.setdefault(
                        order_id, set()
                    ).add(parsed["packet_id"])

                    match = matcher.match(parsed["seller_sku"])

                    order, item = build_order_objects(
                        account, parsed, match
                    )

                    candidates.append(
                        (batch, raw, parsed, order, item)
                    )

                    batch_counts[batch.pk] += 1

            if not recognized:
                raise OrderProcessingError(
                    f"No supported order sheets in report {batch.pk}."
                )

        results = Counter()
        runs = {}

        # Aggregate order-level status from item statuses.
        for batch, raw, parsed, order, item in candidates:

            statuses = order_statuses[
                order.marketplace_order_id
            ]

            packets = order_packets[
                order.marketplace_order_id
            ]

            if len(statuses) == 1:
                order.status = next(iter(statuses))
            else:
                order.status = "mixed"

            if len(packets) == 1:
                order.packet_id = next(iter(packets))
            else:
                order.packet_id = ""

            if account.marketplace == "MYNTRA":
                order.credit_reason = ""

            order.full_clean(
                validate_unique=False,
                validate_constraints=False,
            )

        # Create permanent records and source observations.

        created_order_ids = set()
        affected_order_ids = set()
        updated_order_ids = set()

        for batch, raw, parsed, order, item in candidates:

            order_created = False
            item_created = False
            item_updated = False

            item.last_report_generated_at = (
                batch.report_generated_at
            )

            validate_status_transition(
                item.status,
                item.status,
            )

            prior_observations = (
                MarketplaceOrderObservation.objects.filter(
                    raw_row=raw
                )
            )

            if prior_observations.exists():
                if (
                    prior_observations.count() != 1
                    or not prior_observations.filter(
                        order_item__order__marketplace_account=account,
                        order_item__order__marketplace_order_id=(
                            order.marketplace_order_id
                        ),
                        order_item__marketplace_order_item_id=(
                            item.marketplace_order_item_id
                        ),
                    ).exists()
                ):
                    raise OrderProcessingError(
                        f"Conflicting observation for raw row {raw.pk}."
                    )

                results["already_processed"] += 1
                continue

            existing = MarketplaceOrder.objects.filter(
                marketplace_account=account,
                marketplace_order_id=order.marketplace_order_id,
            ).first()

            if existing:

                if existing.seller_id != account.seller_id:
                    raise OrderProcessingError(
                        "Existing order seller mismatch."
                    )

                if (
                    existing.order_date != order.order_date
                    or existing.currency != order.currency
                ):
                    raise OrderProcessingError(
                        "Existing order date or currency differs. "
                        "Manual review required."
                    )

                existing_item = MarketplaceOrderItem.objects.filter(
                    order=existing,
                    marketplace_order_item_id=(
                        item.marketplace_order_item_id
                    ),
                ).first()

                if existing_item:

                    try:
                        update_result = update_existing_order_item(
                            existing=existing_item,
                            incoming=item,
                            report_generated_at=batch.report_generated_at,
                        )
                    except OrderUpdateError as exc:
                        raise OrderProcessingError(
                            f"Item {item.marketplace_order_item_id}: {exc}"
                        ) from exc

                    item_updated = update_result["updated"]
                    saved_item = existing_item

                else:

                    item.order = existing
                    item.save(force_insert=True)

                    saved_item = item
                    item_created = True

            else:

                order.last_imported_at = timezone.now()
                order.save(force_insert=True)

                created_order_ids.add(order.pk)

                item.order = order
                item.save(force_insert=True)

                saved_item = item
                order_created = True
                item_created = True

            affected_order_ids.add(saved_item.order_id)

            if (
                not order_created
                and saved_item.order_id not in created_order_ids
                and (item_updated or item_created)
            ):
                updated_order_ids.add(saved_item.order_id)

            observations = MarketplaceOrderObservation.objects.filter(
                raw_row=raw
            )

            if observations.exists():

                if (
                    observations.count() != 1
                    or not observations.filter(
                        order_item=saved_item
                    ).exists()
                ):
                    raise OrderProcessingError(
                        f"Conflicting observation for raw row {raw.pk}."
                    )

                results["already_processed"] += 1
                continue

            if batch.pk not in runs:

                runs[batch.pk] = MarketplaceProcessingRun.objects.create(
                    import_batch=batch,
                    processor_name=processor.PROCESSOR_NAME,
                    processor_version=processor.PROCESSOR_VERSION,
                    status="processing",
                    total_rows=batch_counts[batch.pk],
                    processed_by=processed_by,
                    started_at=timezone.now(),
                    processing_metadata={
                        "mode": "version_controlled_order_import",
                        "report_generated_at": (
                            batch.report_generated_at.isoformat()
                        ),
                        "report_version_source": (
                            batch.report_version_source
                        ),
                        "report_generated_at_verified": bool(
                            batch.file_metadata.get(
                                "report_version", {}
                            ).get("verified", False)
                        ),
                    },
                )

            run = runs[batch.pk]

            observation = MarketplaceOrderObservation(
                raw_row=raw,
                processing_run=run,
                order_item=saved_item,
                reported_status=parsed["credit_reason"],
                normalized_status=parsed["status"],
                reported_quantity=parsed["quantity"],
                reported_listed_price=parsed["supplier_listed_price"],
                reported_discounted_price=parsed["supplier_discounted_price"],
                report_generated_at=batch.report_generated_at,
            )

            observation.full_clean()
            observation.save(force_insert=True)

            if item_created:
                run.created_rows += 1
                results["created_items"] += 1

            elif item_updated:
                run.updated_rows += 1
                results["updated_items"] += 1
                results["existing_items"] += 1

            else:
                run.skipped_rows += 1
                results["unchanged_items"] += 1
                results["existing_items"] += 1

            if order_created:
                results["created_orders"] += 1
            elif not item_created:
                results["existing_orders"] += 1

            results["created_observations"] += 1

        for order_id in sorted(affected_order_ids):

            saved_order = MarketplaceOrder.objects.get(
                pk=order_id,
                marketplace_account=account,
            )

            statuses = list(
                MarketplaceOrderItem.objects.filter(
                    order=saved_order
                ).values_list("status", flat=True)
            )

            aggregate_status = aggregate_order_status(statuses)

            if (
                saved_order.status != aggregate_status
                and order_id not in created_order_ids
            ):
                updated_order_ids.add(order_id)

            saved_order.status = aggregate_status
            saved_order.last_imported_at = timezone.now()

            saved_order.save(update_fields=[
                "status",
                "last_imported_at",
                "updated_at",
            ])

        results["updated_orders"] = len(updated_order_ids)

        for batch_id, run in runs.items():

            run.skipped_rows = (
                run.total_rows
                - run.created_rows
                - run.updated_rows
            )

            run.status = "completed"
            run.completed_at = timezone.now()

            run.save(update_fields=[
                "created_rows",
                "updated_rows",
                "skipped_rows",
                "status",
                "completed_at",
            ])

        results["processing_runs"] = len(runs)
        results["validated_rows"] = len(candidates)
        results["unique_orders"] = len(order_headers)
        results["unique_order_items"] = len(seen)

        return dict(results)
