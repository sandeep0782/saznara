"""Read-only, scoped report of marketplace items awaiting SKU mapping."""
from io import BytesIO
from django.db.models import Count, Max, Min, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

HEADERS = (
    "Marketplace", "Company", "Seller account", "Seller account ID",
    "Marketplace SKU", "Catalog ID", "Product name", "Size",
    "Unmapped order lines", "Ordered units", "Delivered units",
    "First order date", "Last order date", "Suggested action",
)

def local_date(value):
    if value is None:
        return ""
    if timezone.is_aware(value):
        value = timezone.localtime(value)
    return value.date().isoformat()

def unmapped_sku_workbook(items):
    rows = items.filter(internal_sku__isnull=True).order_by().values(
        "order__marketplace_account_id",
        "order__marketplace_account__marketplace",
        "order__marketplace_account__seller__company",
        "order__marketplace_account__account_name",
        "order__marketplace_account__seller_account_id",
        "seller_sku", "marketplace_catalog_id", "size",
    ).annotate(
        title=Max("product_name"),
        lines=Count("pk"),
        units=Sum("quantity", default=0),
        delivered=Sum("quantity", filter=Q(status="delivered"), default=0),
        first_date=Min("order__order_date"),
        last_date=Max("order__order_date"),
    ).order_by("-delivered", "-units", "order__marketplace_account_id", "seller_sku", "marketplace_catalog_id", "size")

    wb = Workbook()
    ws = wb.active
    ws.title = "Unmapped SKUs"
    ws.freeze_panes = "A2"
    ws.append(HEADERS)
    for cell in ws[1]:
        cell.font = Font(name="Calibri", bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="334155")
        cell.alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 24
    widths = (16, 24, 25, 20, 45, 22, 34, 14, 20, 18, 18, 19, 19, 36)
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width

    for row_number, row in enumerate(rows.iterator(chunk_size=1000), 2):
        sku = str(row["seller_sku"] or "").strip()
        action = "Review SKU code" if not sku or sku.lower().startswith(("http://", "https://")) else "Create or map existing SKU"
        values = (
            row["order__marketplace_account__marketplace"],
            row["order__marketplace_account__seller__company"],
            row["order__marketplace_account__account_name"],
            row["order__marketplace_account__seller_account_id"],
            sku, row["marketplace_catalog_id"], row["title"], row["size"],
            row["lines"], row["units"], row["delivered"],
            local_date(row["first_date"]), local_date(row["last_date"]), action,
        )
        for i, value in enumerate(values, 1):
            cell = ws.cell(row=row_number, column=i)
            if i in (9, 10, 11):
                cell.value = value or 0
            else:
                # Text cells preserve long numeric IDs and prevent formula interpretation.
                cell.value = "" if value is None else str(value)
                cell.data_type = "s"
    ws.auto_filter.ref = ws.dimensions
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()

def export_unmapped_skus(items):
    response = HttpResponse(
        unmapped_sku_workbook(items),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="octo-unmapped-skus.xlsx"'
    response["Cache-Control"] = "private, no-store"
    return response
