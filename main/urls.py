"""
URL configuration for sku project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.urls import path

from .views import *

from main.views import octo_warehouses

from main.views import octo_return_reconciliation

# Temporarily disabled OCTO modules.
# Existing views, models and historical data are preserved.
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect


@login_required
def octo_disabled_module(request, *args, **kwargs):
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD"])

    return redirect("octo_dashboard")


urlpatterns = [
    path(
        "octo/warehouses/",
        octo_disabled_module,
        name="octo_warehouses",
    ),

    path("", octo_dashboard, name="home"),
    path("add_vendor/", Change__Vendor, name="add_vendor"),
    path("vendor/change/<int:pid>/", Change__Vendor, name="change_vendor"),
    path("view_vendors/", View__Vendors, name="view_vendors"),
    path("view_sku/", View__SKU, name="view_sku"),
    path("add_sku/", Change__SKU, name="add_sku"),
    path("change_sku/<int:pid>/", Change__SKU, name="change_sku"),
    path("delete_sku/<int:pid>/", Delete__SKU, name="delete_sku"),
    # path('import_sku/', Import__SKU, name='import_sku'),
    path("view_brand/", View__Brand, name="view_brand"),
    path("add_brand/", Change__Brand, name="add_brand"),
    path("change_brand/<int:id>/", Change__Brand, name="change_brand"),
    path("delete_brand/<int:id>/", Delete__Brand, name="delete_brand"),
    path("view_article_type/", View__Article__Type, name="view_article_type"),
    path("add_article_type/", Change__Article__Type, name="add_article_type"),
    path(
        "change_article_type/<int:id>/",
        Change__Article__Type,
        name="change_article_type",
    ),
    path(
        "delete_article_type/<int:id>/",
        Delete__Article__Type,
        name="delete_article_type",
    ),
    path("view_gender/", View__Gender, name="view_gender"),
    path("add_gender/", Change__Gender, name="add_gender"),
    path("change_gender/<int:id>/", Change__Gender, name="change_gender"),
    path("delete_gender/<int:id>/", Delete__Gender, name="delete_gender"),
    path("view_size/", View__Size, name="view_size"),
    path("add_size/", Change__Size, name="add_size"),
    path("change_size/<int:id>/", Change__Size, name="change_size"),
    path("delete_size/<int:id>/", Delete__Size, name="delete_size"),
    path("view_color/", View__Color, name="view_color"),
    path("add_color/", Change__Color, name="add_color"),
    path("change_color/<int:id>/", Change__Color, name="change_color"),
    path("delete_color/<int:id>/", Delete__Color, name="delete_color"),
    path("view_uom", View__UOM, name="view_uom"),
    path("add_uom/", Change__UOM, name="add_uom"),
    path("change_uom/<int:id>/", Change__UOM, name="change_uom"),
    path("delete_uom/<int:id>/", Delete__UOM, name="delete_uom"),
    path("copy-sku/<int:pid>/", Copy__SKU, name="copy_sku"),
    path("meesho/", Meesho_Template, name="meesho"),
    path("flipkart/", Flipkart_Template, name="flipkart"),
    path("snapdeal/", Snapdeal_Template, name="snapdeal"),
    path("myntra/", Myntra_Template, name="myntra"),
    path("save_video/", save_video, name="save_video"),
    path("record/", record_video_page, name="record_video"),
    path("view_vms/", View__VMS, name="view_vms"),
    path("print_sku/<int:pid>/", Print__SKU, name="print_sku"),
    path("print_barcode/<int:pid>/", Print__Barcode, name="print_barcode"),
    path("download-database/", download_database, name="download_database"),
    path("sku/<int:id>/images/", upload_sku_images, name="upload_sku_images"),
    path(
        "meesho/stock-zero/<int:sku_id>/",
        meesho_stock_zero,
        name="meesho_stock_zero",
    ),
]


# OCTO Marketplace Operations
urlpatterns += [
    path(
        "octo/dashboard/",
        octo_dashboard,
        name="octo_dashboard",
    ),
    path(
        "octo/accounts/",
        octo_marketplace_accounts,
        name="octo_marketplace_accounts",
    ),
]


urlpatterns += [
    path(
        "octo/accounts/<int:account_id>/edit/",
        octo_marketplace_accounts,
        name="octo_account_edit",
    ),
    path(
        "octo/accounts/<int:account_id>/action/",
        octo_account_action,
        name="octo_account_action",
    ),
]


# OCTO Universal Reports
urlpatterns += [
    path(
        "octo/reports/",
        octo_reports,
        name="octo_reports",
    ),
    path(
        "octo/reports/<int:batch_id>/download/",
        octo_report_download,
        name="octo_report_download",
    ),
]


urlpatterns += [
    path(
        "octo/reports/<int:batch_id>/",
        octo_report_detail,
        name="octo_report_detail",
    ),
]


urlpatterns += [
    path(
        "octo/orders/",
        octo_orders,
        name="octo_orders",
    ),
]


urlpatterns += [
    path(
        "octo/reports/<int:batch_id>/delete/",
        octo_report_delete,
        name="octo_report_delete",
    ),
]


urlpatterns += [
    path(
        "octo/returns/",
        octo_disabled_module,
        name="octo_returns",
    ),

    path(
        "octo/return-reconciliation/",
        octo_disabled_module,
        name="octo_return_reconciliation",
    ),

]


urlpatterns += [
    path(
        "octo/warehouse/receiving/",
        octo_disabled_module,
        name="octo_warehouse_receiving",
    ),
]


urlpatterns += [
    path(
        "octo/warehouse/receipts/<int:receipt_id>/",
        octo_disabled_module,
        name="octo_warehouse_receipt_detail",
    ),
]

from main.octo_connector import upload_order_report
urlpatterns += [path("octo/api/v1/order-reports/", upload_order_report, name="octo_connector_upload")]

from main.octo_integrations_view import octo_integrations
urlpatterns += [path("octo/integrations/", octo_integrations, name="octo_integrations")]

from main.octo_pairing import octo_connector_pair, octo_connector_identity
urlpatterns += [path("octo/integrations/pair/", octo_connector_pair, name="octo_connector_pair"), path("octo/api/v1/connector/account/", octo_connector_identity, name="octo_connector_identity")]

from main.octo_channel_health_view import octo_channel_health
urlpatterns += [
    path("octo/integrations/health/", octo_channel_health, name="octo_channel_health"),
    path("octo/integrations/health/<int:account_id>/", octo_channel_health, name="octo_channel_health_detail"),
]


from main.octo_connection_center import octo_connection_center

urlpatterns += [
    path(
        "octo/connections/",
        octo_connection_center,
        name="octo_connection_center",
    ),
]

# OCTO local read-only browser comparison pilot.
from django.urls import path as _octo_preview_path
from main.octo_direct_preview import octo_direct_order_preview
urlpatterns += [
    _octo_preview_path(
        "octo/api/v1/direct-order-preview/",
        octo_direct_order_preview,
        name="octo_direct_order_preview",
    ),
]

# Local direct status review: separate login and CSRF-protected confirmation.
from django.urls import path as _octo_status_review_path
from main.octo_direct_status_review import octo_direct_status_review
urlpatterns += [
    _octo_status_review_path(
        "octo/direct-status-review/",
        octo_direct_status_review,
        name="octo_direct_status_review",
    ),
]
