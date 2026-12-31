"""Controlled historical Order Report version backfill."""

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from main.models import (
    MarketplaceAccount,
    MarketplaceImportBatch,
    MarketplaceOrderItem,
    MarketplaceOrderObservation,
)

from main.services.octo_report_version import (
    normalize_report_timestamp,
)


class VersionBackfillError(ValueError):
    """Historical report requires manual review."""


@transaction.atomic
def backfill_report_version(
    batch_id,
    report_generated_at,
    reviewed_by,
    source="manual",
    dry_run=True,
):
    """Assign a reviewed historical report timestamp.

    Dry-run mode is enabled by default.
    Existing business data is never modified.
    """

    if (
        not reviewed_by
        or not reviewed_by.is_authenticated
        or not reviewed_by.is_active
        or not reviewed_by.is_superuser
    ):
        raise VersionBackfillError(
            "Active superuser authorization is required."
        )

    if source not in {"manual", "filename", "metadata"}:
        raise VersionBackfillError(
            "Invalid report version source."
        )

    generated_at = normalize_report_timestamp(
        report_generated_at
    )

    account_id = MarketplaceImportBatch.objects.values_list(
        "marketplace_account_id",
        flat=True,
    ).get(pk=batch_id)

    if not dry_run:
        MarketplaceAccount.objects.filter(
            pk=account_id
        ).update(
            is_active=F("is_active")
        )

    MarketplaceAccount.objects.select_for_update().get(
        pk=account_id
    )

    batch = MarketplaceImportBatch.objects.select_for_update().get(
        pk=batch_id,
        marketplace_account_id=account_id,
    )

    if batch.report_type != "orders":
        raise VersionBackfillError(
            "Selected report is not an Order Report."
        )

    if batch.status != "completed":
        raise VersionBackfillError(
            "Report storage is incomplete."
        )

    if batch.report_generated_at is not None:
        raise VersionBackfillError(
            "Report already has an assigned version."
        )

    if generated_at > batch.created_at:
        raise VersionBackfillError(
            "Generation time cannot be later than upload time."
        )

    if MarketplaceImportBatch.objects.filter(
        marketplace_account_id=account_id,
        report_type="orders",
        status="completed",
        report_generated_at=generated_at,
    ).exclude(pk=batch.pk).exists():
        raise VersionBackfillError(
            "Another report already has this version."
        )

    observations = list(
        MarketplaceOrderObservation.objects.filter(
            raw_row__import_batch=batch,
        ).select_related(
            "order_item",
            "order_item__order",
            "processing_run",
        )
    )

    item_ids = set()

    for observation in observations:

        item = observation.order_item

        if item.order.marketplace_account_id != account_id:
            raise VersionBackfillError(
                "Cross-account observation conflict."
            )

        if observation.processing_run.import_batch_id != batch.pk:
            raise VersionBackfillError(
                "Observation processing run mismatch."
            )

        if observation.processing_run.status != "completed":
            raise VersionBackfillError(
                "Observation processing run is incomplete."
            )

        if observation.report_generated_at is not None:
            raise VersionBackfillError(
                "Observation already has a version."
            )

        if item.last_report_generated_at is not None:
            raise VersionBackfillError(
                "Order item already has a version."
            )

        if item.observations.count() != 1:
            raise VersionBackfillError(
                "Multiple observations require manual review."
            )

        if item.status != observation.normalized_status:
            raise VersionBackfillError(
                "Current item status differs from observation."
            )

        item_ids.add(item.pk)

    result = {
        "dry_run": dry_run,
        "report_id": batch.pk,
        "account_id": account_id,
        "filename": batch.file_name,
        "report_generated_at": generated_at.isoformat(),
        "version_source": source,
        "observations": len(observations),
        "order_items": len(item_ids),
    }

    if dry_run:
        return result

    metadata = dict(batch.file_metadata or {})

    metadata["report_version"] = {
        "generated_at": generated_at.isoformat(),
        "source": source,
        "verified": False,
        "historical_backfill": True,
        "reviewed_by": reviewed_by.pk,
        "reviewed_at": timezone.now().isoformat(),
    }

    batch.report_generated_at = generated_at
    batch.report_version_source = source
    batch.file_metadata = metadata

    batch.save(update_fields=[
        "report_generated_at",
        "report_version_source",
        "file_metadata",
    ])

    observation_count = (
        MarketplaceOrderObservation.objects.filter(
            raw_row__import_batch=batch,
            report_generated_at__isnull=True,
        ).update(
            report_generated_at=generated_at
        )
    )

    item_count = MarketplaceOrderItem.objects.filter(
        pk__in=item_ids,
        order__marketplace_account_id=account_id,
        last_report_generated_at__isnull=True,
    ).update(
        last_report_generated_at=generated_at
    )

    if (
        observation_count != len(observations)
        or item_count != len(item_ids)
    ):
        raise VersionBackfillError(
            "Backfill count mismatch. Transaction rolled back."
        )

    return result
