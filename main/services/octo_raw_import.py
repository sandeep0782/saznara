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
from django.db.models import F

from main.services.octo_report_version import (
    ReportVersionError,
    normalize_report_timestamp,
    validate_order_report_version,
)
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



def find_completed_order_report_duplicate(account, uploaded_file):
    """Find an identical completed order report within the authorized account."""

    if not account.pk or not account.is_active:
        return None

    size = getattr(uploaded_file, "size", None)

    if size is None or not 0 < size <= MAX_FILE_SIZE:
        return None

    candidates = MarketplaceImportBatch.objects.filter(
        marketplace_account_id=account.pk,
        report_type="orders",
        status="completed",
        file_size=size,
    )

    if not candidates.exists():
        return None

    digest = hashlib.sha256()
    total = 0

    uploaded_file.seek(0)

    try:
        for chunk in uploaded_file.chunks():
            total += len(chunk)

            if total > MAX_FILE_SIZE:
                return None

            digest.update(chunk)
    finally:
        uploaded_file.seek(0)

    if total != size:
        return None

    return candidates.filter(
        file_checksum=digest.hexdigest()
    ).first()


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


def validate_order_report_content(
    marketplace, content, extension
):
    from main.services.octo_report_classification import (
        classify_report,
        ReportClassificationError,
    )

    metadata = {"sheets": []}
    sheets = {}
    total_rows = 0
    total_cells = 0

    for sheet_index, sheet_name, row_number, row_data in iter_report_rows(
        content, extension, metadata
    ):
        total_rows += 1
        total_cells += len(row_data)

        if total_rows > MAX_ROWS:
            raise RawImportError("Report exceeds maximum row limit.")

        if len(row_data) > MAX_COLUMNS:
            raise RawImportError("Report exceeds maximum column limit.")

        if total_cells > MAX_CELLS:
            raise RawImportError("Report exceeds maximum cell limit.")

        if sheet_index not in sheets:
            sheets[sheet_index] = {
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
            sheets[sheet_index]["data_rows"] += 1

    try:
        classification = classify_report(
            marketplace,
            "auto",
            list(sheets.values()),
        )

    except ReportClassificationError as exc:
        raise RawImportError(str(exc)) from exc

    if classification["detected_type"] != "orders":
        raise RawImportError(
            "Invalid Order Report. Please upload a supported "
            "marketplace order report."
        )

    if not classification["recognized_data_rows"]:
        raise RawImportError(
            "The Order Report contains no order data rows."
        )

    return classification


def import_marketplace_report(
    marketplace_account,
    uploaded_file,
    uploaded_by=None,
    report_type="other",
    period_start=None,
    period_end=None,
    orders_only=False,
    report_generated_at=None,
    report_version_source="unknown",
    enforce_report_version=False,
):
    """Archive an original report and preserve its raw rows.

    Caller must authorize access to the marketplace account.
    All Order Reports require version validation.
    Automatically detected Order Reports cannot bypass this rule.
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

    if orders_only and report_type not in {"auto", "orders"}:
        raise RawImportError("Only Order Reports are permitted.")

    # Order Report version protection cannot be disabled.
    if (
        orders_only
        or report_type == "orders"
        or enforce_report_version
    ):
        if report_type not in {"auto", "orders"}:
            raise RawImportError(
                "Order Report version validation requires "
                "an Order Report."
            )

        orders_only = True
        enforce_report_version = True

    if enforce_report_version:
        if not orders_only:
            raise RawImportError(
                "Version enforcement requires Order Report validation."
            )

        if report_version_source not in {
            "manual", "filename", "metadata"
        }:
            raise RawImportError(
                "A valid report version source is required."
            )

        try:
            report_generated_at = normalize_report_timestamp(
                report_generated_at
            )
        except ReportVersionError as exc:
            raise RawImportError(str(exc)) from exc

    elif report_generated_at is not None:
        raise RawImportError(
            "Report timestamps require version enforcement."
        )

    elif report_version_source != "unknown":
        raise RawImportError(
            "A version source requires a report timestamp."
        )

    if enforce_report_version and report_version_source == "filename":
        from main.services.octo_report_timestamp import auto_report_version
        from datetime import date
        import re
        try:
            expected = auto_report_version(marketplace_account.marketplace, filename)
            dates = re.findall(r"\d{4}-\d{2}-\d{2}", filename)
            if len(dates) != 3 or expected != report_generated_at:
                raise ValueError("Report version does not match filename.")
            start, end = map(date.fromisoformat, dates[:2] if marketplace_account.marketplace == "MEESHO" else dates[-2:])
            if (period_start is not None and period_start != start) or (period_end is not None and period_end != end):
                raise ValueError("Report period does not match filename.")
            period_start, period_end = start, end
        except ValueError as exc:
            raise RawImportError(str(exc)) from exc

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

    if orders_only:
        validate_order_report_content(
            marketplace_account.marketplace,
            content,
            extension,
        )

        report_type = "orders"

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
            if enforce_report_version:
                MarketplaceAccount.objects.filter(
                    pk=account_id
                ).update(
                    is_active=F("is_active")
                )

            account = (
                MarketplaceAccount.objects
                .select_for_update()
                .get(pk=account_id)
            )

            if not account.is_active:
                raise RawImportError(
                    "Marketplace account is inactive."
                )

            if MarketplaceImportBatch.objects.filter(
                **duplicate_filter
            ).exists():
                raise DuplicateReportError(
                    "This report has already been imported."
                )

            if enforce_report_version:
                try:
                    report_generated_at = (
                        validate_order_report_version(
                            account_id=account_id,
                            report_generated_at=report_generated_at,
                            period_start=period_start,
                            period_end=period_end,
                            meesho_filename=(
                                filename
                                if account.marketplace == "MEESHO"
                                and report_version_source == "filename"
                                else None
                            ),
                        )
                    )
                except ReportVersionError as exc:
                    raise RawImportError(str(exc)) from exc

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
                report_generated_at=report_generated_at,
                report_version_source=report_version_source,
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

            if orders_only and (
                classification["detected_type"] != "orders"
                or not classification["recognized_data_rows"]
            ):
                raise RawImportError(
                    "Only recognized, non-empty Order Reports are permitted."
                )

            # Final classification must never bypass
            # mandatory Order Report version protection.
            is_order_report = (
                classification["report_type"] == "orders"
                or classification["detected_type"] == "orders"
            )

            if is_order_report and not enforce_report_version:
                raise RawImportError(
                    "Order Report detected. "
                    "A report generation timestamp and valid "
                    "version source are required. "
                    "Please upload using the Order Report workflow."
                )

            if is_order_report and report_generated_at is None:
                raise RawImportError(
                    "Order Report generation timestamp is required."
                )

            batch.report_type = classification["report_type"]

            metadata["report_classification"] = classification

            metadata["total_cells"] = total_cells

            if enforce_report_version:
                metadata["report_version"] = {
                    "generated_at": report_generated_at.isoformat(),
                    "source": report_version_source,
                    "verified": False,
                    "enforced": True,
                }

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
