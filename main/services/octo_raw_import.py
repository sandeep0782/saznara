"""Universal OCTO marketplace raw report importer."""

import csv
import hashlib
import io
import math
import uuid
import zipfile

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import xlrd

from charset_normalizer import from_bytes
from openpyxl import load_workbook

from django.core.files.base import ContentFile
from django.db import transaction, IntegrityError, OperationalError
from django.utils import timezone

from main.models import (
    MarketplaceAccount,
    MarketplaceImportBatch,
    MarketplaceRawData,
)


SUPPORTED_FORMATS = {'.csv', '.tsv', '.txt', '.xls', '.xlsm', '.xlsx'}

MAX_FILE_SIZE = 50 * 1024 * 1024
MAX_UNCOMPRESSED_SIZE = 250 * 1024 * 1024
MAX_ROWS = 500000
MAX_COLUMNS = 2000
MAX_CELLS = 5000000
BULK_BATCH_SIZE = 500


class RawImportError(ValueError):
    pass


class DuplicateReportError(RawImportError):
    pass


def calculate_file_checksum(content):
    return hashlib.sha256(content).hexdigest()


def serialize_cell(value):
    """Convert spreadsheet values into JSON-safe values."""

    if value is None or isinstance(value, (str, bool, int)):
        return value

    if isinstance(value, float):
        if not math.isfinite(value):
            return {
                "type": "float",
                "value": str(value),
            }
        return value

    if isinstance(value, (datetime, date, time)):
        return {
            "type": type(value).__name__,
            "value": value.isoformat(),
        }

    if isinstance(value, timedelta):
        return {
            "type": "timedelta",
            "value": str(value),
        }

    if isinstance(value, Decimal):
        return {
            "type": "decimal",
            "value": str(value),
        }

    raise RawImportError(
        f"Unsupported cell value: {type(value).__name__}"
    )


def validate_report_file(filename, content):
    extension = Path(filename).suffix.lower()

    if extension not in SUPPORTED_FORMATS:
        raise RawImportError("Unsupported report format.")

    if not content:
        raise RawImportError("Uploaded file is empty.")

    if len(content) > MAX_FILE_SIZE:
        raise RawImportError("File exceeds the 50 MB limit.")

    if extension in {".xlsx", ".xlsm"}:
        if not zipfile.is_zipfile(io.BytesIO(content)):
            raise RawImportError("Invalid Excel workbook.")

        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            members = archive.infolist()

            if len(members) > 10000:
                raise RawImportError(
                    "Workbook contains too many archive entries."
                )

            total_size = sum(
                item.file_size for item in members
            )

            if total_size > MAX_UNCOMPRESSED_SIZE:
                raise RawImportError(
                    "Workbook exceeds decompression limit."
                )

            if any(item.flag_bits & 1 for item in members):
                raise RawImportError(
                    "Encrypted workbooks are not supported."
                )

    return extension


def serialize_excel_cell(cell):
    value = cell.value
    data_type = getattr(cell, "data_type", None)

    if data_type == "f":
        if isinstance(value, str):
            return {
                "type": "formula",
                "value": value,
            }

        if hasattr(value, "__dict__"):
            return {
                "type": type(value).__name__,
                "value": {
                    key: serialize_cell(item)
                    for key, item in vars(value).items()
                },
            }

        raise RawImportError("Unsupported Excel formula.")

    if data_type == "e":
        return {
            "type": "excel_error",
            "value": value,
        }

    return serialize_cell(value)


def read_xlsx_report(content, metadata):
    workbook = load_workbook(
        io.BytesIO(content),
        read_only=True,
        data_only=False,
        keep_links=False,
    )

    try:
        for sheet_index, sheet in enumerate(workbook.worksheets):
            if (sheet.max_column or 0) > MAX_COLUMNS:
                raise RawImportError(
                    f"Too many columns in {sheet.title}"
                )

            if (sheet.max_row or 0) > MAX_ROWS:
                raise RawImportError(
                    f"Too many rows in {sheet.title}"
                )

            metadata["sheets"].append({
                "name": sheet.title,
                "index": sheet_index,
                "state": sheet.sheet_state,
            })

            # Some marketplace Excel exports contain incorrect
            # worksheet dimensions. Read the actual XML rows.

            row_width = sheet.max_column or 0

            sheet.reset_dimensions()

            for row_number, row in enumerate(
                sheet.iter_rows(), start=1
            ):

                if row_number > MAX_ROWS:
                    raise RawImportError("Too many Excel rows.")

                row_width = max(row_width, len(row))

                if row_width > MAX_COLUMNS:
                    raise RawImportError("Too many Excel columns.")

                values = [
                    serialize_excel_cell(cell)
                    for cell in row
                ]

                values.extend(
                    [None] * (row_width - len(values))
                )

                yield (
                    sheet_index,
                    sheet.title,
                    row_number,
                    values,
                )

        metadata["chart_sheets"] = [
            sheet.title for sheet in workbook.chartsheets
        ]

    finally:
        workbook.close()


def read_xls_report(content, metadata):
    workbook = xlrd.open_workbook(
        file_contents=content,
        on_demand=True,
    )

    try:
        for sheet_index in range(workbook.nsheets):
            sheet = workbook.sheet_by_index(sheet_index)

            if sheet.ncols > MAX_COLUMNS:
                raise RawImportError("Too many XLS columns.")

            if sheet.nrows > MAX_ROWS:
                raise RawImportError("Too many XLS rows.")

            metadata["sheets"].append({
                "name": sheet.name,
                "index": sheet_index,
            })

            for row_index in range(sheet.nrows):
                values = []

                for cell in sheet.row(row_index):
                    value = cell.value

                    if cell.ctype in {
                        xlrd.XL_CELL_EMPTY,
                        xlrd.XL_CELL_BLANK,
                    }:
                        value = None

                    elif cell.ctype == xlrd.XL_CELL_DATE:
                        value = {
                            "type": "xls_date_serial",
                            "value": cell.value,
                            "datemode": workbook.datemode,
                        }

                    elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                        value = bool(value)

                    elif cell.ctype == xlrd.XL_CELL_ERROR:
                        value = {
                            "type": "excel_error",
                            "value": value,
                        }

                    if not isinstance(value, dict):
                        value = serialize_cell(value)

                    values.append(value)

                yield (
                    sheet_index,
                    sheet.name,
                    row_index + 1,
                    values,
                )

            workbook.unload_sheet(sheet_index)

    finally:
        workbook.release_resources()


def read_csv_report(content, extension, metadata):
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"

    else:
        try:
            content.decode("utf-8-sig")
            encoding = "utf-8-sig"

        except UnicodeDecodeError:
            detected = from_bytes(content).best()

            if detected is None:
                raise RawImportError(
                    "Unable to detect CSV encoding."
                )

            encoding = detected.encoding

    text = content.decode(encoding, errors="strict")

    if "\x00" in text:
        raise RawImportError("Invalid text report.")

    if extension in {".tsv", ".txt"}:
        dialect = csv.excel_tab
    else:
        try:
            dialect = csv.Sniffer().sniff(
                text[:65536],
                delimiters=",;\t|",
            )
        except csv.Error:
            dialect = csv.excel

    metadata["encoding"] = encoding
    metadata["delimiter"] = dialect.delimiter
    metadata["quotechar"] = dialect.quotechar
    metadata["doublequote"] = dialect.doublequote
    metadata["escapechar"] = dialect.escapechar
    metadata["skipinitialspace"] = False

    metadata["sheets"].append({
        "name": "CSV" if extension == ".csv" else "TSV",
        "index": 0,
    })

    sheet_name = metadata["sheets"][0]["name"]

    reader = csv.reader(
        io.StringIO(text, newline=""),
        dialect=dialect,
        skipinitialspace=False,
        strict=True,
    )

    for row_number, row in enumerate(reader, start=1):
        yield (0, sheet_name, row_number, row)


def iter_report_rows(content, extension, metadata):
    if extension in {".xlsx", ".xlsm"}:
        yield from read_xlsx_report(content, metadata)

    elif extension == ".xls":
        yield from read_xls_report(content, metadata)

    else:
        yield from read_csv_report(
            content, extension, metadata
        )


def import_marketplace_report(
    marketplace_account,
    uploaded_file,
    uploaded_by=None,
    report_type="other",
    period_start=None,
    period_end=None,
):
    """Archive an original report and preserve its raw rows.

    Caller must authorize access to the marketplace account.
    This function does not update business transactions.
    """

    if not isinstance(marketplace_account, MarketplaceAccount):
        raise RawImportError("Invalid marketplace account.")

    if not marketplace_account.pk:
        raise RawImportError("Marketplace account must be saved.")

    if report_type not in {
        "auto", "orders", "returns", "rto", "settlement",
        "gst", "bank", "ads", "claims", "other",
    }:
        raise RawImportError("Invalid report type.")

    if period_start and period_end and period_start > period_end:
        raise RawImportError("Invalid report period.")

    if transaction.get_connection().in_atomic_block:
        raise RawImportError(
            "Raw importer requires an independent transaction."
        )

    filename = Path(
        str(uploaded_file.name).replace("\\", "/")
    ).name

    if not filename or len(filename) > 255:
        raise RawImportError("Invalid report filename.")

    uploaded_file.seek(0)
    content = uploaded_file.read(MAX_FILE_SIZE + 1)

    extension = validate_report_file(filename, content)
    checksum = calculate_file_checksum(content)

    account_id = marketplace_account.pk

    duplicate_filter = {
        "marketplace_account_id": account_id,
        "file_checksum": checksum,
    }

    if MarketplaceImportBatch.objects.filter(
        **duplicate_filter
    ).exists():
        raise DuplicateReportError(
            "This report has already been imported."
        )

    metadata = {
        "parser_version": 1,
        "sheets": [],
    }

    stored_name = None

    storage = MarketplaceImportBatch._meta.get_field(
        "original_file"
    ).storage

    total_rows = 0
    total_cells = 0
    buffer = []
    classification_sheets = {}

    try:
        with transaction.atomic():
            account = (
                MarketplaceAccount.objects
                .select_for_update()
                .get(pk=account_id)
            )

            if not account.is_active:
                raise RawImportError(
                    "Marketplace account is inactive."
                )

            batch = MarketplaceImportBatch.objects.create(
                marketplace_account=account,
                uploaded_by=uploaded_by,
                report_type=(
                    "other" if report_type == "auto"
                    else report_type
                ),
                file_name=filename,
                file_checksum=checksum,
                file_size=len(content),
                file_format=extension.lstrip("."),
                period_start=period_start,
                period_end=period_end,
                status="processing",
            )

            archive_name = (
                f"octo/{account_id}/"
                f"{uuid.uuid4().hex}{extension}"
            )

            stored_name = storage.save(
                archive_name,
                ContentFile(content),
            )

            batch.original_file.name = stored_name

            for (
                sheet_index,
                sheet_name,
                row_number,
                row_data,
            ) in iter_report_rows(
                content, extension, metadata
            ):
                total_rows += 1
                total_cells += len(row_data)

                if sheet_index not in classification_sheets:

                    classification_sheets[sheet_index] = {
                        "sheet_index": sheet_index,
                        "sheet_name": sheet_name,
                        "header": row_data,
                        "data_rows": 0,
                    }

                elif any(
                    value is not None
                    and (
                        not isinstance(value, str)
                        or value.strip()
                    )
                    for value in row_data
                ):

                    classification_sheets[
                        sheet_index
                    ]["data_rows"] += 1

                if total_rows > MAX_ROWS:
                    raise RawImportError(
                        "Report exceeds maximum row limit."
                    )

                if len(row_data) > MAX_COLUMNS:
                    raise RawImportError(
                        "Report exceeds maximum column limit."
                    )

                if total_cells > MAX_CELLS:
                    raise RawImportError(
                        "Report exceeds maximum cell limit."
                    )

                buffer.append(
                    MarketplaceRawData(
                        import_batch=batch,
                        sheet_index=sheet_index,
                        sheet_name=sheet_name,
                        row_number=row_number,
                        row_data=row_data,
                    )
                )

                if len(buffer) >= BULK_BATCH_SIZE:
                    MarketplaceRawData.objects.bulk_create(
                        buffer,
                        batch_size=BULK_BATCH_SIZE,
                    )
                    buffer.clear()

            if buffer:
                MarketplaceRawData.objects.bulk_create(
                    buffer,
                    batch_size=BULK_BATCH_SIZE,
                )

            from main.services.octo_report_classification import (
                classify_report,
                ReportClassificationError,
            )

            try:

                classification = classify_report(
                    account.marketplace,
                    report_type,
                    list(classification_sheets.values()),
                )

            except ReportClassificationError as exc:

                raise RawImportError(str(exc)) from exc

            batch.report_type = classification["report_type"]

            metadata["report_classification"] = classification

            metadata["total_cells"] = total_cells

            batch.total_rows = total_rows
            batch.created_rows = total_rows
            batch.sheet_count = len(metadata["sheets"])
            batch.file_metadata = metadata
            batch.status = "completed"
            batch.completed_at = timezone.now()

            batch.save(update_fields=[
                "original_file",
                "report_type",
                "total_rows",
                "created_rows",
                "sheet_count",
                "file_metadata",
                "status",
                "completed_at",
            ])

        return batch

    except Exception as exc:
        if stored_name:
            storage.delete(stored_name)

        if isinstance(exc, IntegrityError):
            if MarketplaceImportBatch.objects.filter(
                **duplicate_filter
            ).exists():
                raise DuplicateReportError(
                    "This report has already been imported."
                ) from exc

        if isinstance(exc, OperationalError):
            if "locked" in str(exc).lower():
                raise RawImportError(
                    "Database is busy. Please retry the upload."
                ) from exc

        raise
