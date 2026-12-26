"""OCTO settlement report reading utilities."""

import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import load_workbook


def read_settlement_report(file_path):
    """Read CSV/XLSX and return headers and nonempty rows."""
    path = Path(file_path)
    extension = path.suffix.lower()

    if extension == ".csv":
        with path.open(
            "r", encoding="utf-8-sig", newline=""
        ) as file:
            rows = list(csv.reader(file))

    elif extension == ".xlsx":
        with path.open("rb") as file:
            workbook = load_workbook(
                file, read_only=True, data_only=True
            )
            try:
                sheet = workbook.active
                rows = list(sheet.iter_rows(values_only=True))
            finally:
                workbook.close()

    else:
        raise ValueError(
            "Unsupported report format. Use .csv or .xlsx."
        )

    rows = [
        list(row)
        for row in rows
        if any(
            value is not None and str(value).strip()
            for value in row
        )
    ]

    if not rows:
        raise ValueError("Settlement report is empty.")

    headers = [
        str(value).strip() if value is not None else ""
        for value in rows[0]
    ]

    if not any(headers):
        raise ValueError("Settlement report has no headers.")

    return {
        "headers": headers,
        "rows": rows[1:],
        "row_count": len(rows) - 1,
    }


VALID_LINE_TYPES = {
    "sale", "commission", "shipping", "refund",
    "return_charge", "gst", "tcs", "tds",
    "adjustment", "other",
}


def validate_settlement_report(report):
    """Validate and normalize a standard OCTO settlement report."""
    required = {"transaction_id", "amount", "line_type"}
    headers = [str(h).strip().lower() for h in report["headers"]]

    if len(headers) != len(set(headers)):
        raise ValueError("Duplicate column headers found.")

    missing = required - set(headers)
    if missing:
        raise ValueError(
            "Missing required columns: " + ", ".join(sorted(missing))
        )

    positions = {name: headers.index(name) for name in required}
    normalized = []
    errors = []
    seen_ids = set()

    for row_number, row in enumerate(report["rows"], start=2):
        try:
            def cell(name):
                index = positions[name]
                return row[index] if index < len(row) else None

            transaction_id = str(
                cell("transaction_id") or ""
            ).strip()

            if not transaction_id:
                raise ValueError("Missing transaction_id")

            if len(transaction_id) > 250:
                raise ValueError("transaction_id exceeds 250 characters")

            if transaction_id in seen_ids:
                raise ValueError("Duplicate transaction_id in report")

            line_type = str(cell("line_type") or "").strip().lower()

            if line_type not in VALID_LINE_TYPES:
                raise ValueError("Invalid line_type")

            raw_amount = cell("amount")
            if raw_amount is None or str(raw_amount).strip() == "":
                raise ValueError("Missing amount")

            amount = Decimal(str(raw_amount).replace(",", "").strip())

            if not amount.is_finite():
                raise ValueError("Amount must be finite")

            amount = amount.quantize(Decimal("0.01"))

            normalized.append({
                "source_transaction_id": transaction_id,
                "line_type": line_type,
                "amount": amount,
            })
            seen_ids.add(transaction_id)

        except (ValueError, InvalidOperation) as exc:
            errors.append({
                "row": row_number,
                "error": str(exc),
            })

    return {
        "valid_rows": normalized,
        "errors": errors,
        "valid_count": len(normalized),
        "error_count": len(errors),
    }



def import_settlement_report(settlement, report):
    """Import validated settlement rows atomically.

    The settlement must be a saved MarketplaceSettlement instance.
    Invalid reports and duplicate transaction IDs are rejected.
    """
    from django.db import transaction
    from main.models import MarketplaceSettlement, MarketplaceSettlementLine

    if not isinstance(settlement, MarketplaceSettlement):
        raise TypeError("Expected a MarketplaceSettlement instance.")

    if settlement.pk is None:
        raise ValueError("Settlement must be saved before importing.")

    result = validate_settlement_report(report)

    if result["errors"]:
        raise ValueError(
            f"Report contains {result['error_count']} invalid row(s): "
            f"{result['errors']}"
        )

    if not result["valid_rows"]:
        raise ValueError("Report contains no valid transactions.")

    with transaction.atomic():
        locked_settlement = (
            MarketplaceSettlement.objects
            .select_for_update()
            .get(pk=settlement.pk)
        )

        transaction_ids = [
            row["source_transaction_id"]
            for row in result["valid_rows"]
        ]

        existing_ids = set(
            MarketplaceSettlementLine.objects.filter(
                settlement=locked_settlement,
                source_transaction_id__in=transaction_ids,
            ).values_list("source_transaction_id", flat=True)
        )

        if existing_ids:
            raise ValueError(
                "Transactions already imported: "
                + ", ".join(sorted(existing_ids))
            )

        lines = [
            MarketplaceSettlementLine(
                settlement=locked_settlement,
                source_transaction_id=row["source_transaction_id"],
                line_type=row["line_type"],
                amount=row["amount"],
                transaction_reference="",
                description="",
            )
            for row in result["valid_rows"]
        ]

        for line in lines:
            line.full_clean()

        MarketplaceSettlementLine.objects.bulk_create(lines)

    return {
        "settlement_id": settlement.pk,
        "imported_count": len(lines),
        "status": "success",
    }
