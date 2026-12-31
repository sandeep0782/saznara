import os
import re
import uuid
from copy import copy
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import openpyxl
import xlrd
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.core.files.storage import default_storage
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt
from openpyxl import load_workbook
from openpyxl.styles import Alignment, PatternFill
from xlutils.copy import copy as xl_copy

from accounts.decorators import admin_only
from main.forms import *
from main.marketplaces.flipkart.validator import validate_flipkart_template
from main.marketplaces.meesho.validator import *
from main.marketplaces.myntra.mappings import *
from main.marketplaces.myntra.validator import (
    validate_myntra_template,
)
from main.marketplaces.mysmme.validator import validate_mysmme_template
from main.marketplaces.nykaa.validator import validate_nykaa_template
from main.marketplaces.snapdeal.validator import validate_snapdeal_template
from main.models import SKU, Article_Type, Brand, Color, Gender, Size, Unit
from main.services.marketplace_mapping import get_marketplace_value
from main.template.mappings import *

from .models import *


# Create your views here.
@login_required
def home(request):

    return render(request, "index.html")


@admin_only
@login_required
def View__Vendors(request):

    search_query = request.GET.get("search", "").strip()

    # Admin sees all profiles
    vendor_list = Profile.objects.all().order_by("-id")

    if search_query:
        vendor_list = vendor_list.filter(company__icontains=search_query)

    paginator = Paginator(vendor_list, 10)

    page = request.GET.get("page")

    try:
        vendors = paginator.page(page)

    except PageNotAnInteger:
        vendors = paginator.page(1)

    except EmptyPage:
        vendors = paginator.page(paginator.num_pages)

    return render(
        request,
        "bag/vendor/view_vendor.html",
        {
            "vendors": vendors,
            "search_query": search_query,
        },
    )


from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404


@login_required
@admin_only
def Change__Vendor(request, id):

    vendor = get_object_or_404(Profile, id=id)

    if request.method == "POST":
        vendor.user.first_name = request.POST.get("first_name")

        vendor.user.last_name = request.POST.get("last_name")

        vendor.user.email = request.POST.get("email")

        vendor.user.save()

        vendor.company = request.POST.get("company")

        vendor.mobile_no = request.POST.get("mobile_no")

        vendor.address = request.POST.get("address")

        vendor.pin = request.POST.get("pin")

        if request.FILES.get("image"):
            vendor.image = request.FILES["image"]

        vendor.save()

        messages.success(request, "Vendor updated successfully.")

        return redirect("view_vendors")

    return render(request, "bag/vendor/change_vendor.html", {"vendor": vendor})


@login_required
def View__Brand(request):
    search_query = request.GET.get("search", "").strip()

    if request.user.is_superuser:
        brand_list = Brand.objects.all().order_by("-id")
    else:
        brand_list = Brand.objects.filter(vendor=request.user.profile).order_by("-id")

    if search_query:
        brand_list = brand_list.filter(name__icontains=search_query)

    paginator = Paginator(brand_list, 10)
    page = request.GET.get("page")

    try:
        brand = paginator.page(page)
    except PageNotAnInteger:
        brand = paginator.page(1)
    except EmptyPage:
        brand = paginator.page(paginator.num_pages)

    return render(
        request,
        "bag/brand/view_brand.html",
        {
            "brand": brand,
            "search_query": search_query,
        },
    )


@login_required
def Change__Brand(request, id=None):
    brand = None
    if id:
        try:
            if request.user.is_superuser:
                brand = Brand.objects.get(id=id)
            else:
                brand = Brand.objects.get(id=id, vendor=request.user.profile)
        except Brand.DoesNotExist:
            messages.info(request, "Brand does not exist")
            return redirect("view_brand")
    if request.method == "POST":
        form = BrandForm(request.POST, request.FILES, instance=brand)
        if form.is_valid():
            pro = form.save(commit=False)

            # Assign vendor
            if not request.user.is_superuser:
                pro.vendor = request.user.profile

                # Prevent multiple brands per vendor
                if (
                    not id
                    and Brand.objects.filter(vendor=request.user.profile).exists()
                ):
                    messages.error(request, "You have already created your brand.")
                    return redirect("view_brand")

            if id:
                pro.modified_by = request.user
                messages.info(request, "Brand modified successfully")
            else:
                pro.created_by = request.user  # Set the user who created the SKU
                messages.info(request, "Brand added successfully")
            pro.save()  # Now save the SKU with all fields
            return redirect("view_brand")
        else:
            messages.info(request, form.errors)
    d = {"brand": brand}
    return render(request, "bag/brand/change_brand.html", d)


@login_required
def Delete__Brand(request, id):
    if not request.user.is_superuser:
        messages.error(request, "Only the administrator can delete brands.")
        return redirect("view_brand")

    try:
        brand = Brand.objects.get(id=id)
        brand.delete()
        messages.success(request, "Brand deleted successfully.")
    except Brand.DoesNotExist:
        messages.error(request, "Brand not found.")

    return redirect("view_brand")


@login_required
def View__Article__Type(request):
    search_query = request.GET.get("search", "").strip()
    at_list = Article_Type.objects.all().order_by("-id")
    if search_query:
        at_list = at_list.filter(name=search_query)

    paginator = Paginator(at_list, 10)  # Show 10 products per page
    page = request.GET.get("page")
    try:
        at = paginator.page(page)
    except PageNotAnInteger:
        at = paginator.page(1)
    except EmptyPage:
        at = paginator.page(paginator.num_pages)
    d = {
        "at": at,
        "search_query": search_query,
    }  # Pass the search query to the template
    return render(request, "bag/at/view_article_type.html", d)


@staff_member_required
def Change__Article__Type(request, id=None):
    at = None
    if id:
        try:
            at = Article_Type.objects.get(id=id)
        except Article_Type.DoesNotExist:
            messages.info(request, "Article Type does not exist")
            return redirect("view_article_type")

    if request.method == "POST":
        form = ATForm(request.POST, request.FILES, instance=at)
        if form.is_valid():
            pro = form.save(commit=False)  # Don't save yet to modify additional fields
            if id:
                pro.modified_by = request.user  # Set the user who modified the SKU
                messages.info(request, "Article Type modified successfully")
            else:
                pro.created_by = request.user  # Set the user who created the SKU
                messages.info(request, "Article Type added successfully")
            pro.save()  # Now save the SKU with all fields
            return redirect("view_article_type")
        else:
            messages.info(request, form.errors)
    d = {"at": at}
    return render(request, "bag/at/change_article_type.html", d)


@staff_member_required
def Delete__Article__Type(request, id):
    at = Article_Type.objects.filter(id=id)
    at.delete()
    return redirect("view_article_type")


@login_required
def View__Gender(request):
    gender = Gender.objects.all().order_by("-id")
    d = {"gender": gender}  # Pass the search query to the template
    return render(request, "bag/gender/view_gender.html", d)


@staff_member_required
def Change__Gender(request, id=None):
    gender = None
    if id:
        try:
            gender = Gender.objects.get(id=id)
        except Gender.DoesNotExist:
            messages.info(request, "Gender Type does not exist")
            return redirect("view_gender")

    if request.method == "POST":
        form = GenderForm(request.POST, request.FILES, instance=gender)
        if form.is_valid():
            pro = form.save(commit=False)  # Don't save yet to modify additional fields
            if id:
                pro.modified_by = request.user  # Set the user who modified the SKU
                messages.info(request, "Gender modified successfully")
            else:
                pro.created_by = request.user  # Set the user who created the SKU
                messages.info(request, "Gender added successfully")
            pro.save()  # Now save the SKU with all fields
            return redirect("view_gender")
        else:
            messages.info(request, form.errors)
    d = {"gender": gender}
    return render(request, "bag/gender/change_gender.html", d)


@staff_member_required
def Delete__Gender(request, id):
    gender = Gender.objects.filter(id=id)
    gender.delete()
    return redirect("view_gender")


@login_required
def View__Size(request):
    search_query = request.GET.get("search", "").strip()
    size_list = Size.objects.all().order_by("-id")
    if search_query:
        size_list = size_list.filter(Q(size=search_query) | Q(abb=search_query))

    paginator = Paginator(size_list, 10)  # Show 10 products per page
    page = request.GET.get("page")
    try:
        size = paginator.page(page)
    except PageNotAnInteger:
        size = paginator.page(1)
    except EmptyPage:
        size = paginator.page(paginator.num_pages)
    d = {
        "size": size,
        "search_query": search_query,
    }  # Pass the search query to the template
    return render(request, "bag/size/view_size.html", d)


@staff_member_required
def Change__Size(request, id=None):
    size = None
    if id:
        try:
            size = Size.objects.get(id=id)
        except Size.DoesNotExist:
            messages.info(request, "Size Type does not exist")
            return redirect("view_size")

    if request.method == "POST":
        form = SizeForm(request.POST, request.FILES, instance=size)
        if form.is_valid():
            pro = form.save(commit=False)  # Don't save yet to modify additional fields
            if id:
                pro.modified_by = request.user  # Set the user who modified the SKU
                messages.info(request, "Size modified successfully")
            else:
                pro.created_by = request.user  # Set the user who created the SKU
                messages.info(request, "Size added successfully")
            pro.save()  # Now save the SKU with all fields
            return redirect("view_size")
        else:
            messages.info(request, form.errors)
    d = {"size": size}
    return render(request, "bag/size/change_size.html", d)


@staff_member_required
def Delete__Size(request, id):
    size = Size.objects.filter(id=id)
    size.delete()
    return redirect("view_size")


@login_required
def View__UOM(request):
    uom = Unit.objects.all().order_by("-id")
    d = {"uom": uom}  # Pass the search query to the template
    return render(request, "bag/uom/view_uom.html", d)


@staff_member_required
def Change__UOM(request, id=None):
    uom = None
    if id:
        try:
            uom = Unit.objects.get(id=id)
        except Unit.DoesNotExist:
            messages.info(request, "Unit Type does not exist")
            return redirect("view_uom")

    if request.method == "POST":
        form = UnitForm(request.POST, request.FILES, instance=uom)
        if form.is_valid():
            pro = form.save(commit=False)  # Don't save yet to modify additional fields
            if id:
                pro.modified_by = request.user  # Set the user who modified the SKU
                messages.info(request, "Unit modified successfully")
            else:
                pro.created_by = request.user  # Set the user who created the SKU
                messages.info(request, "Unit added successfully")
            pro.save()  # Now save the SKU with all fields
            return redirect("view_uom")
        else:
            messages.info(request, form.errors)
    d = {"uom": uom}
    return render(request, "bag/uom/change_uom.html", d)


@staff_member_required
def Delete__UOM(request, id):
    uom = Unit.objects.filter(id=id)
    uom.delete()
    return redirect("view_uom")


@login_required
def View__Color(request):
    search_query = request.GET.get("search", "").strip()
    color_list = Color.objects.all().order_by("-id")
    if search_query:
        color_list = color_list.filter(color=search_query)

    paginator = Paginator(color_list, 10)  # Show 10 products per page
    page = request.GET.get("page")
    try:
        color = paginator.page(page)
    except PageNotAnInteger:
        color = paginator.page(1)
    except EmptyPage:
        color = paginator.page(paginator.num_pages)
    d = {
        "color": color,
        "search_query": search_query,
    }  # Pass the search query to the template
    return render(request, "bag/color/view_color.html", d)


@staff_member_required
def Change__Color(request, id=None):
    color = None
    if id:
        try:
            color = Color.objects.get(id=id)
        except Color.DoesNotExist:
            messages.info(request, "Color Type does not exist")
            return redirect("view_color")

    if request.method == "POST":
        form = ColorForm(request.POST, request.FILES, instance=color)
        if form.is_valid():
            pro = form.save(commit=False)  # Don't save yet to modify additional fields
            if id:
                pro.modified_by = request.user  # Set the user who modified the SKU
                messages.info(request, "Color modified successfully")
            else:
                pro.created_by = request.user  # Set the user who created the SKU
                messages.info(request, "Color added successfully")
            pro.save()  # Now save the SKU with all fields
            return redirect("view_color")
        else:
            messages.info(request, form.errors)
    d = {"color": color}
    return render(request, "bag/color/change_color.html", d)


@staff_member_required
def Delete__Color(request, id):
    c = Color.objects.filter(id=id)
    c.delete()
    return redirect("view_color")


@login_required
def get_filtered_skus(request):
    search_query = request.GET.get("search", "").strip()

    sku_list = SKU.objects.all().order_by("-id")

    if search_query:
        search_terms = search_query.split("%")

        for term in search_terms:
            term = term.strip()
            if term:
                sku_list = sku_list.filter(
                    Q(ref_no__icontains=term)
                    | Q(vendor__company__icontains=term)
                    | Q(sku__icontains=term)
                    | Q(brand__name__icontains=term)
                    | Q(style_no__icontains=term)
                    | Q(color__color__icontains=term)
                    | Q(article_type__name__icontains=term)
                )

    return sku_list, search_query


@login_required(login_url="login")
def View__SKU(request):

    # GET PARAMETERS
    search_query = request.GET.get("search", "").strip()
    export = request.GET.get("export")

    # BASE QUERYSET
    if request.user.is_superuser:
        # Admin can see all SKUs
        sku_list = SKU.objects.all().order_by("-id")
    else:
        # Vendor can see only own SKUs
        sku_list = SKU.objects.filter(vendor=request.user.profile).order_by("-id")

    # FILTERING
    if search_query:
        search_terms = search_query.split("%")

        for term in search_terms:
            term = term.strip()

            if term:
                sku_list = sku_list.filter(
                    Q(ref_no__icontains=term)
                    | Q(vendor__company__icontains=term)
                    | Q(sku__icontains=term)
                    | Q(brand__name__icontains=term)
                    | Q(style_no__icontains=term)
                    | Q(color__color__icontains=term)
                    | Q(article_type__name__icontains=term)
                    | Q(supplier__icontains=term)
                )

    # EXPORT
    if export == "meesho":
        return Meesho_Template(request, sku_list)

    if export == "flipkart":
        return Flipkart_Template(request, sku_list)

    if export == "snapdeal":
        return Snapdeal_Template(request, sku_list)

    if export == "myntra":
        return Myntra_Template(request, sku_list)

    if export == "mysmme":
        return Mysmme_Template(request, sku_list)

    if export == "nykaa":
        return Nykaa_Template(request, sku_list)

    # PAGINATION
    paginator = Paginator(sku_list, 10)
    page = request.GET.get("page")

    try:
        sku = paginator.page(page)
    except PageNotAnInteger:
        sku = paginator.page(1)
    except EmptyPage:
        sku = paginator.page(paginator.num_pages)

    return render(
        request, "sku/view_sku.html", {"sku": sku, "search_query": search_query}
    )


# @login_required
# def Change__SKU(request, pid=None):
#     sku = None

#     brand = (
#         Brand.objects.all()
#         if request.user.is_superuser
#         else Brand.objects.filter(vendor=request.user.profile)
#     )
#     gender = Gender.objects.all()
#     article_type = Article_Type.objects.all()
#     size = Size.objects.all()
#     color = Color.objects.all()
#     vendor = Profile.objects.all()

#     selected_gender = Gender.objects.filter(name__iexact="Women").first()
#     selected_article_type = Article_Type.objects.filter(name__iexact="Sarees").first()
#     selected_size = Size.objects.filter(size__iexact="Free Size").first()
#     if pid:
#         sku = SKU.objects.filter(id=pid).first()
#         if not sku:
#             messages.error(request, "SKU does not exist")
#             return redirect("view_sku")

#     if request.method == "POST":
#         form = SKUForm(request.POST, request.FILES, instance=sku)

#         if form.is_valid():
#             obj = form.save(commit=False)

#             if pid:
#                 obj.modified_by = request.user
#                 messages.success(request, "SKU updated successfully")
#             else:
#                 obj.created_by = request.user
#                 obj.vendor = request.user.profile
#                 obj.gender = selected_gender
#                 obj.article_type = selected_article_type
#                 obj.size = selected_size
#                 messages.success(request, "SKU created successfully")

#             obj.save()
#             return redirect("view_sku")

#         else:
#             # IMPORTANT: return form WITH ERRORS
#             messages.error(request, "Please correct the errors below")
#     else:
#         form = SKUForm(instance=sku)

#     context = {
#         "form": form,
#         "sku": sku,
#         "brand": brand,
#         "gender": gender,
#         "article_type": article_type,
#         "size": size,
#         "color": color,
#         "vendor": vendor,
#         "BLOUSE_CHOICES": BLOUSE_CHOICES,
#         "BORDER_CHOICES": BORDER_CHOICES,
#         "PRINT_PATTERN_TYPE_CHOICES": PRINT_PATTERN_TYPE_CHOICES,
#         "SAREE_FABRIC_CHOICES": SAREE_FABRIC_CHOICES,
#         "TRANSPARENCY_CHOICES": TRANSPARENCY_CHOICES,
#         "TYPE_CHOICES": TYPE_CHOICES,
#         "BLOUSE_LENGTH_SIZE_CHOICES": BLOUSE_LENGTH_SIZE_CHOICES,
#         "SAREE_LENGTH_SIZE_CHOICES": SAREE_LENGTH_SIZE_CHOICES,
#         "BLOUSE_COLOR_CHOICES": BLOUSE_COLOR_CHOICES,
#         "BLOUSE_FABRIC_CHOICES": BLOUSE_FABRIC_CHOICES,
#         "BLOUSE_PATTERN_CHOICES": BLOUSE_PATTERN_CHOICES,
#         "BORDER_WIDTH_CHOICES": BORDER_WIDTH_CHOICES,
#         "LOOM_TYPE_CHOICES": LOOM_TYPE_CHOICES,
#         "OCCASION_CHOICES": OCCASION_CHOICES,
#         "ORNAMENTATION_CHOICES": ORNAMENTATION_CHOICES,
#         "PALLU_DETAILS_CHOICES": PALLU_DETAILS_CHOICES,
#         "DESIGN_PATTERN_CHOICES": DESIGN_PATTERN_CHOICES,
#     }

#     return render(request, "sku/change_sku.html", context)


@login_required
def Change__SKU(request, pid=None):

    sku = None

    # ---------------------------------------------------------
    # MASTER DATA
    # ---------------------------------------------------------

    brand = (
        Brand.objects.all()
        if request.user.is_superuser
        else Brand.objects.filter(vendor=request.user.profile)
    )

    gender = Gender.objects.all()
    article_type = Article_Type.objects.all()
    size = Size.objects.all()
    color = Color.objects.all()
    vendor = Profile.objects.all()

    selected_gender = Gender.objects.filter(name__iexact="Women").first()

    selected_article_type = Article_Type.objects.filter(name__iexact="Sarees").first()

    selected_size = Size.objects.filter(size__iexact="Free Size").first()

    # ---------------------------------------------------------
    # GET SKU
    # ---------------------------------------------------------

    if pid:
        sku = SKU.objects.filter(id=pid).first()

        if not sku:
            messages.error(request, "SKU does not exist")
            return redirect("view_sku")

    # ---------------------------------------------------------
    # POST
    # ---------------------------------------------------------

    if request.method == "POST":
        form = SKUForm(request.POST, request.FILES, instance=sku)

        if form.is_valid():
            obj = form.save(commit=False)

            # -------------------------------------------------
            # CREATED / UPDATED
            # -------------------------------------------------

            if pid:
                obj.modified_by = request.user

            else:
                obj.created_by = request.user
                obj.vendor = request.user.profile
                obj.gender = selected_gender
                obj.article_type = selected_article_type
                obj.size = selected_size

            # -------------------------------------------------
            # IMAGE URL LIST
            # -------------------------------------------------

            image_urls = []

            # Always check Image URL 1 to Image URL 6
            for number in range(1, 7):
                value = request.POST.get(f"image_url_{number}", "").strip()

                if value:
                    image_urls.append(value)

            # Save JSON list
            obj.image_urls = image_urls

            # -------------------------------------------------
            # SAVE
            # -------------------------------------------------

            obj.save()

            if pid:
                messages.success(request, "SKU updated successfully")
            else:
                messages.success(request, "SKU created successfully")

            return redirect("view_sku")

        else:
            messages.error(request, "Please correct the errors below")

    else:
        form = SKUForm(instance=sku)

    # ---------------------------------------------------------
    # IMAGE URLS FOR TEMPLATE
    # ---------------------------------------------------------

    if request.method == "POST":
        # Keep submitted values if form validation fails
        existing_image_urls = []

        for number in range(1, 7):
            value = request.POST.get(f"image_url_{number}", "").strip()

            existing_image_urls.append(value)

    else:
        # Existing database values
        existing_image_urls = list(sku.image_urls or []) if sku else []

        # Always show 6 fields
        while len(existing_image_urls) < 6:
            existing_image_urls.append("")

    # ---------------------------------------------------------
    # CONTEXT
    # ---------------------------------------------------------

    context = {
        "form": form,
        "sku": sku,
        # Image URL fields
        "existing_image_urls": existing_image_urls,
        "brand": brand,
        "gender": gender,
        "article_type": article_type,
        "size": size,
        "color": color,
        "vendor": vendor,
        "BLOUSE_CHOICES": BLOUSE_CHOICES,
        "BORDER_CHOICES": BORDER_CHOICES,
        "PRINT_PATTERN_TYPE_CHOICES": PRINT_PATTERN_TYPE_CHOICES,
        "SAREE_FABRIC_CHOICES": SAREE_FABRIC_CHOICES,
        "TRANSPARENCY_CHOICES": TRANSPARENCY_CHOICES,
        "TYPE_CHOICES": TYPE_CHOICES,
        "BLOUSE_LENGTH_SIZE_CHOICES": BLOUSE_LENGTH_SIZE_CHOICES,
        "SAREE_LENGTH_SIZE_CHOICES": SAREE_LENGTH_SIZE_CHOICES,
        "BLOUSE_COLOR_CHOICES": BLOUSE_COLOR_CHOICES,
        "BLOUSE_FABRIC_CHOICES": BLOUSE_FABRIC_CHOICES,
        "BLOUSE_PATTERN_CHOICES": BLOUSE_PATTERN_CHOICES,
        "BORDER_WIDTH_CHOICES": BORDER_WIDTH_CHOICES,
        "LOOM_TYPE_CHOICES": LOOM_TYPE_CHOICES,
        "OCCASION_CHOICES": OCCASION_CHOICES,
        "ORNAMENTATION_CHOICES": ORNAMENTATION_CHOICES,
        "PALLU_DETAILS_CHOICES": PALLU_DETAILS_CHOICES,
        "DESIGN_PATTERN_CHOICES": DESIGN_PATTERN_CHOICES,
    }

    return render(request, "sku/change_sku.html", context)


@login_required
def Delete__SKU(request, pid):
    sku = SKU.objects.get(id=pid)  # Fetch the SKU object
    sku.delete()
    return redirect("view_sku")


@login_required
def Print__SKU(request, pid):
    sku = SKU.objects.get(id=pid)  # Fetch the SKU object
    if len(sku.sku) < 1:
        messages.warning(
            request,
            "SKU code is not in a proper format, hence barcode cannot be printed",
        )
        return redirect("view_sku")

    if sku.brand.name == "SUHA":
        return render(request, "sku/print_suha.html", {"sku": sku})
    elif (
        sku.brand.name == "NYRIKA"
        or sku.brand.name == "INDIE PICKS"
        or sku.brand.name == "FYREROSE"
        or sku.brand.name == "BUDA JEANS"
        or sku.brand.name == "SVARAA"
    ):
        return render(request, "sku/print_ajio.html", {"sku": sku})
    else:
        return render(request, "sku/print_myntra.html", {"sku": sku})


@login_required
def Print__Barcode(request, pid):
    sku = SKU.objects.get(id=pid)  # Fetch the SKU object
    if len(sku.sku) < 1:
        messages.warning(
            request,
            "SKU code is not in a proper format, hence barcode cannot be printed",
        )
        return redirect("view_sku")
    return render(request, "sku/print_barcode.html", {"sku": sku})


@login_required
def Copy__SKU(request, pid=None):

    if not pid:
        messages.error(request, "No SKU ID provided.")
        return redirect("view_sku")

    try:
        sku = SKU.objects.get(id=pid)
    except SKU.DoesNotExist:
        messages.error(request, "SKU does not exist.")
        return redirect("view_sku")

    with transaction.atomic():
        # Get all SKUs of the same vendor
        skus = SKU.objects.filter(vendor=sku.vendor)

        max_number = 0
        prefix = ""
        width = 4

        for s in skus:
            style = str(s.style_no or "")
            match = re.search(r"([A-Za-z]*)(\d+)$", style)

            if match:
                prefix = match.group(1)
                number = int(match.group(2))
                width = len(match.group(2))

                max_number = max(max_number, number)

        # Generate next style number
        new_style_no = f"{prefix}{str(max_number + 1).zfill(width)}"

        # Clone the SKU
        new_sku = copy(sku)
        new_sku.pk = None
        new_sku.id = None

        # Do not reuse the original SKU's barcode
        new_sku.barcode_image = None

        # Set new style number
        new_sku.style_no = new_style_no

        # Save (your save() method will generate SKU, VAN, EAN, Barcode)
        new_sku.save()

    messages.success(request, f"SKU copied successfully with Style No {new_style_no}")

    return redirect("view_sku")


@login_required
def Snapdeal_Template1(request, sku_list):
    sku_list, _ = get_filtered_skus(request)

    validation_errors = validate_snapdeal_template(sku_list)

    if validation_errors:
        return render(
            request,
            "validation/snapdeal_error.html",
            {"validation_errors": validation_errors},
        )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Snapdeal Saree Template"

    # =========================================================
    # SNAPDEAL HEADERS
    # =========================================================
    headers = [
        "Offer Group Name",
        "SKU Code",
        "Brand",
        "Product Name",
        "Color",
        "Fabric",
        "Set Contents",
        "Type",
        "Manufacturer's Name & Address",
        "Saree Length(in metre)",
        "Blouse Piece Length (in meter)",
        "Country of Origin or Manufacture or Assembly",
        "Packer's Name & Address",
        "Net Contents",
        "Pattern",
        "Pack",
        "Saree Type",
        "Style Code/Name",
        "MRP",
        "Selling Price",
        "Inventory",
        "Shipping Time in Days",
        "Height (cm)",
        "Width (cm)",
        "Length (cm)",
        "Weight (g)",
        "Image 1",
        "Image 2",
        "Image 3",
        "Image 4",
        "Image 5",
        "Image 6",
        "Image 7",
        "Image 8",
        "Image 9",
        "Image 10",
        "Image 11",
        "Image 12",
        "Description",
        "EAN",
        "UPC",
        "Blouse Fabric",
        "Blouse Color",
        "Border Specific",
        "Saree width(in metre)",
        "Product Weight (in kg)",
        "Common or Generic Name of the commodity",
        "Importer's Name & Address",
        "Marketer's Name & Address",
        "Blouse Pattern",
        "Pattern or Print Type",
        "Brand Color",
        "Generic Keywords",
    ]

    ws.append(headers)

    # =========================================================
    # ROWS
    # =========================================================
    for sku in sku_list:
        vendor_address = ""

        if sku.vendor:
            vendor_address = f"{sku.vendor.company}, {sku.vendor.address}"

        color = ""
        if sku.color:
            color = SNAPDEAL_COLOR_MAPPING.get(sku.color.color, sku.color.color)

        blouse_color = ""
        if sku.get_blouse_color_display:
            blouse_color = MEESHO_COLOR_MAPPING.get(
                sku.get_blouse_color_display(), sku.get_blouse_color_display()
            )

        occasion = ""
        if sku.occasion:
            occasion = MEESHO_OCCASION_MAPPING.get(
                sku.get_occasion_display(), sku.get_occasion_display()
            )

        ws.append(
            [
                # Offer Group Name
                "",
                # SKU Code
                sku.sku or "",
                # Brand
                sku.brand.name if sku.brand else "",
                # Product Name
                "",  # Is should be blank as per snapdeal template
                # Color
                color,
                # Fabric
                sku.get_saree_fabric_display() if sku.saree_fabric else "",
                # Set Contents
                SNAPDEAL_SET_CONTENTS_MAPPING.get(sku.blouse, "Without Blouse Piece"),
                # Type
                sku.get_type_display() if sku.type else "",
                # Manufacturer Name & Address
                vendor_address,
                # Saree Length
                float(sku.saree_length or 5.5),
                # Blouse Length
                float(sku.blouse_length or 0.8),
                # Country
                "India",
                # Packer
                vendor_address,
                # Net Contents
                "1",
                # Pattern
                sku.get_pattern_display() if sku.pattern else "",
                # Pack
                "Pack of 1",
                # Saree Type
                "Regular Saree",
                # Style Code/Name
                sku.sku or sku.ref_no or "",
                # MRP
                sku.mrp or "",
                # Selling Price
                (sku.sale_price + 300) if sku.sale_price else "",
                # Inventory
                100,
                # Shipping Time
                "2",
                # Height
                "30",
                # Width
                "25",
                # Length
                "5",
                # Weight grams
                400,
                # Images
                sku.product_image_link_1 or "",
                sku.product_image_link_2 or "",
                sku.product_image_link_3 or "",
                sku.product_image_link_4 or "",
                # Image 5-12 blank
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                # Description
                sku.style_description or "",
                # EAN
                "",
                # UPC
                "",
                # Blouse Fabric
                sku.get_blouse_fabric_display() if sku.blouse_fabric else "",
                # Blouse Color
                # blouse_color,
                get_snapdeal_blouse_color(sku.blouse_color) if sku.blouse_color else "",
                # Border Specific
                sku.get_border_display() if sku.border else "",
                # Saree width
                "1.08",
                # Product Weight kg
                0.4,
                # Generic Name
                "Saree",
                # Importer
                "",
                # Marketer
                vendor_address,
                # Blouse Pattern
                get_snapdeal_blouse_pattern(sku.blouse_pattern)
                if sku.blouse_pattern
                else "",
                # sku.get_blouse_pattern_display()
                # if sku.blouse_pattern else "",
                # Pattern or Print Type
                sku.get_print_or_pattern_type_display()
                if sku.print_or_pattern_type
                else "",
                # Occasion
                occasion,
                # Brand Color
                color,
                # Generic Keywords
                "",
            ]
        )

    # =========================================================
    # RESPONSE
    # =========================================================
    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    response["Content-Disposition"] = (
        'attachment; filename="snapdeal_saree_template.xlsx"'
    )

    wb.save(response)

    return response


@login_required
def Myntra_Template1(request, sku_list):
    sku_list, _ = get_filtered_skus(request)

    validation_errors = validate_myntra_template(sku_list)

    if validation_errors:
        return render(
            request,
            "validation/myntra_error.html",
            {"validation_errors": validation_errors},
        )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sarees"

    # ======================================================
    # TOP HEADERS
    # ======================================================

    ws.merge_cells("A1:J1")
    ws["A1"] = "Version : 13"
    ws["A1"].alignment = Alignment(horizontal="left")

    yellow = PatternFill(fill_type="solid", start_color="FFFF99", end_color="FFFF99")
    pink = PatternFill(fill_type="solid", start_color="E53888", end_color="E53888")
    green = PatternFill(fill_type="solid", start_color="00FF00", end_color="00FF00")
    orange = PatternFill(fill_type="solid", start_color="EB5B00", end_color="EB5B00")

    ws.merge_cells("A2:AG2")
    ws["A2"] = (
        "Business (Information required for Style Creation/Legal Compliance/Order Tracking)"
    )
    ws["A2"].fill = green

    ws.merge_cells("AH2:BP2")
    ws["AH2"] = (
        "Discoverability - Attributes required for Product Description and Cataloguing"
    )
    ws["AH2"].fill = pink

    ws.merge_cells("BQ2:BU2")
    ws["BQ2"] = "Sizing - Mandatory Measurements"
    ws["BQ2"].fill = green

    ws.merge_cells("BV2:CB2")
    ws["BV2"] = "Images"
    ws["BV2"].fill = orange

    headers = [
        "styleId",
        "styleGroupId",
        "vendorSkuCode",
        "vendorArticleNumber",
        "vendorArticleName",
        "brand",
        "Manufacturer Name and Address with Pincode",
        "Packer Name and Address with Pincode",
        "Importer Name and Address with Pincode",
        "Country Of Origin",
        "Country Of Origin2",
        "Country Of Origin3",
        "Country Of Origin4",
        "Country Of Origin5",
        "articleType",
        "Brand Size",
        "Standard Size",
        "is Standard Size present on Label",
        "Brand Colour (Remarks)",
        "GTIN",
        "HSN",
        "SKUCode",
        "MRP",
        "ISP",
        "AgeGroup",
        "Prominent Colour",
        "Second Prominent Colour",
        "Third Prominent Colour",
        "FashionType",
        "Usage",
        "Year",
        "season",
        "AI Label",
        "List View Name",
        "Product Details",
        "styleNote",
        "materialCareDescription",
        "sizeAndFitDescription",
        "productDisplayName",
        "tags",
        "addedDate",
        "Color Variant GroupId",
        "Type",
        "Saree Fabric",
        "Blouse Fabric",
        "Blouse",
        "Pattern",
        "Print or Pattern Type",
        "Ornamentation",
        "Border",
        "Occasion",
        "Wash Care",
        "Trends",
        "Sustainable",
        "Main Trend",
        "Multipack Set",
        "Net Quantity Unit",
        "Theme",
        "Stitch",
        "Theme 1",
        "Technique",
        "Care for me",
        "Where-to-wear",
        "Style Tip",
        "BIS Expiry Date",
        "BIS Certificate Image URL",
        "BIS Certificate Number",
        "Net Quantity",
        "Bust ( Inches )",
        "Hip ( Inches )",
        "Outseam Length ( Inches )",
        "To Fit Waist ( Inches )",
        "Waist ( Inches )",
        "Front Image",
        "Side Image",
        "Back Image",
        "Detail Angle",
        "Look Shot Image",
        "Additional Image 1",
        "Additional Image 2",
    ]

    ws.append(headers)

    # ======================================================
    # STYLE GROUP
    # ======================================================

    sku_list = sku_list.order_by("van")

    previous_van = None
    style_group_id = 0

    for sku in sku_list:
        if previous_van != sku.van:
            style_group_id += 1
            previous_van = sku.van

        manufacturer = ""
        if sku.vendor:
            manufacturer = (
                f"{sku.vendor.company}, {sku.vendor.address}, {sku.vendor.pin}"
            )

        ws.append(
            [
                sku.old_sku or "",
                style_group_id,
                sku.sku or "",
                sku.van or "",
                sku.style_description or "",
                sku.brand.name if sku.brand else "",
                manufacturer,
                manufacturer,
                "",
                "India",
                "",
                "",
                "",
                "",
                sku.article_type.name.title() if sku.article_type else "",
                "One Size"
                if sku.size and sku.size.size == "Free Size"
                else (sku.size.size if sku.size else "FREE SIZE"),
                "Onesize"
                if sku.size and sku.size.size == "Free Size"
                else (sku.size.size if sku.size else "FREE SIZE"),
                "Yes",
                get_myntra_color(sku.color.color) if sku.color else "",
                "",
                sku.hsn or "5407",
                "",
                sku.mrp or "",
                sku.mrp or "",
                "Adults-Women",
                get_myntra_color(sku.color.color) if sku.color else "",
                "",
                "",
                "Fashion",
                "Ethnic",
                datetime.now().year if sku.style_description else "",
                "Spring",
                "",
                "",
                sku.style_description or "",
                sku.style_description or "",
                # content
                "",
                "",
                sku.style_description or "",
                "",
                "",
                "",
                # sku.get_type_display() if sku.type else "",
                get_myntra_technique(sku.type) if sku.type else "",
                get_myntra_saree_fabric(sku.saree_fabric) if sku.saree_fabric else "",
                get_myntra_blouse_fabric(sku.blouse_fabric)
                if sku.blouse_fabric
                else "",
                get_myntra_blouse(sku.blouse) if sku.blouse else "",
                get_myntra_pattern(sku.pattern) if sku.pattern else "",
                get_myntra_print_or_pattern_type(sku.print_or_pattern_type)
                if sku.print_or_pattern_type
                else "",
                get_myntra_ornamentation(sku.ornamentation)
                if sku.ornamentation
                else "",
                get_myntra_border(sku.border) if sku.border else "",
                # get_myntra_occasion(sku.get_occasion_display()) if sku.occasion else "",
                get_myntra_occasion(sku.occasion) if sku.occasion else "",
                "Dry Clean",
                "",
                "",
                "",
                "NA",
                "Piece",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "1",
                "",
                "",
                "",
                "",
                "",
                sku.product_image_link_1 or "",
                sku.product_image_link_2 or "",
                sku.product_image_link_3 or "",
                sku.product_image_link_4 or "",
                "",
                "",
                "",
            ]
        )

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    response["Content-Disposition"] = (
        'attachment; filename="Myntra Listing Template.xlsx"'
    )

    wb.save(response)

    return response


@login_required
def View__VMS(request):
    if request.user.is_staff:
        vms_list = VMS.objects.all().order_by("-id")
    else:
        profile = Profile.objects.get(user=request.user)
        vms_list = VMS.objects.filter(vendor=profile).order_by("-id")

    if request.method == "GET":
        search_query = request.GET.get("search", "").strip()
        start_date = request.GET.get("start_date")
        end_date = request.GET.get("end_date")

        # Filter by start date
        if start_date:
            try:
                parsed_start_date = datetime.strptime(start_date, "%Y-%m-%d")
                vms_list = vms_list.filter(created_at__gte=parsed_start_date)
            except ValueError:
                pass  # Ignore invalid date

        # Filter by end date (inclusive of the entire day)
        if end_date:
            try:
                parsed_end_date = datetime.strptime(end_date, "%Y-%m-%d") + timedelta(
                    days=1
                )
                vms_list = vms_list.filter(created_at__lt=parsed_end_date)
            except ValueError:
                pass

        # Search filter by tracking_id
        if search_query:
            vms_list = vms_list.filter(Q(tracking_id__icontains=search_query))

        # Pagination
        paginator = Paginator(vms_list, 10)
        page = request.GET.get("page", 1)
        try:
            vms = paginator.page(page)
        except PageNotAnInteger:
            vms = paginator.page(1)
        except EmptyPage:
            vms = paginator.page(paginator.num_pages)

        context = {
            "vms": vms,
            "search_query": search_query,
            "start_date": start_date,
            "end_date": end_date,
        }

        return render(request, "vms/view_vms.html", context)


@login_required
def Delete__VMS(request):
    if request.method == "GET":
        search_query = request.GET.get("search", "").strip()
        start_date = request.GET.get("start_date")
        end_date = request.GET.get("end_date")

        vms_list = VMS.objects.all().order_by("-id")

        # Filter by start date
        if start_date:
            try:
                parsed_start_date = datetime.strptime(start_date, "%Y-%m-%d")
                vms_list = vms_list.filter(created_at__gte=parsed_start_date)
            except ValueError:
                pass  # Ignore invalid date

        # Filter by end date (inclusive of the entire day)
        if end_date:
            try:
                parsed_end_date = datetime.strptime(end_date, "%Y-%m-%d") + timedelta(
                    days=1
                )
                vms_list = vms_list.filter(created_at__lt=parsed_end_date)
            except ValueError:
                pass

        # Search filter by tracking_id
        if search_query:
            vms_list = vms_list.filter(Q(tracking_id__icontains=search_query))

        # Pagination
        paginator = Paginator(vms_list, 10)
        page = request.GET.get("page", 1)
        try:
            vms = paginator.page(page)
        except PageNotAnInteger:
            vms = paginator.page(1)
        except EmptyPage:
            vms = paginator.page(paginator.num_pages)

        context = {
            "vms": vms,
            "search_query": search_query,
            "start_date": start_date,
            "end_date": end_date,
        }

        return render(request, "vms/view_vms.html", context)


@csrf_exempt
@login_required
def save_video(request):
    if request.method == "POST":
        tracking_id = request.POST.get("tracking_id")
        video_file = request.FILES.get("video_file")
        transaction_type = request.POST.get("transaction_type")
        profile = Profile.objects.get(user=request.user)

        vms = VMS.objects.create(
            vendor=profile,
            tracking_id=tracking_id,
            video_type=transaction_type,
            video_file=video_file,
        )

        return JsonResponse({"status": "success", "vms_id": vms.id})

    return JsonResponse({"status": "error"}, status=400)


@login_required
def record_video_page(request):
    return render(
        request, "vms/record_video.html"
    )  # use the full path inside 'templates'


@login_required
def download_database(request):
    db_path = settings.DATABASES["default"]["NAME"]
    db_file = Path(db_path)

    if not db_file.exists():
        return HttpResponse("Database file not found", status=404)

    # timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    timestamp = datetime.now(ZoneInfo("Asia/Kolkata"))
    filename = f"{timestamp}_database_backup.sqlite3"

    return FileResponse(
        open(db_file, "rb"),
        as_attachment=True,
        filename=filename,
    )


@login_required
def Flipkart_Template(request, sku_list):

    validation_errors = validate_flipkart_template(sku_list)

    if validation_errors:
        return render(
            request,
            "validation/flipkart_error.html",
            {"validation_errors": validation_errors},
        )

    template_path = os.path.join(
        settings.BASE_DIR,
        "main",
        "marketplaces",
        "flipkart",
        "C_sari_f4d245f65fbb4767_0208-0936FK_REQQQKFLOKT6Q.xls",
    )

    rb = xlrd.open_workbook(
        template_path,
        formatting_info=True,
        on_demand=False,
    )

    sheet_index = rb.sheet_names().index("sari")

    wb = xl_copy(rb)

    ws = wb.get_sheet(sheet_index)

    # Excel G5
    row = 4
    col = 6

    # Process and write each SKU in the SAME loop
    for sku in sku_list:
        # ---------------------------------------------------------
        # Marketplace values for THIS SKU
        # ---------------------------------------------------------

        color = get_marketplace_value(
            "FLIPKART",
            "COLOR",
            sku.color.color if sku.color else None,
        )

        blouse = get_marketplace_value(
            "FLIPKART",
            "BLOUSE",
            sku.get_blouse_display() if sku.blouse else None,
        )

        border = get_marketplace_value(
            "FLIPKART",
            "BORDER",
            sku.get_border_display() if sku.border else None,
        )

        saree_fabric = get_marketplace_value(
            "FLIPKART",
            "SAREE_FABRIC",
            sku.get_saree_fabric_display() if sku.saree_fabric else None,
        )

        blouse_fabric = get_marketplace_value(
            "FLIPKART",
            "BLOUSE_FABRIC",
            sku.get_blouse_fabric_display() if sku.blouse_fabric else None,
        )

        occasion = get_marketplace_value(
            "FLIPKART",
            "OCCASION",
            sku.get_occasion_display() if sku.occasion else None,
        )

        ornamentation = get_marketplace_value(
            "FLIPKART",
            "ORNAMENTATION",
            sku.get_ornamentation_display() if sku.ornamentation else None,
        )

        pattern = get_marketplace_value(
            "FLIPKART",
            "PATTERN",
            sku.get_pattern_display() if sku.pattern else None,
        )

        blouse_pattern = get_marketplace_value(
            "FLIPKART",
            "BLOUSE_PATTERN",
            sku.get_blouse_pattern_display() if sku.blouse_pattern else None,
        )

        print_pattern_type = get_marketplace_value(
            "FLIPKART",
            "PRINT_OR_PATTERN_TYPE",
            sku.get_print_or_pattern_type_display()
            if sku.print_or_pattern_type
            else None,
        )

        technique = get_marketplace_value(
            "FLIPKART",
            "TECHNIQUE",
            sku.get_type_display() if sku.type else None,
        )

        border_width = get_marketplace_value(
            "FLIPKART",
            "BORDER_WIDTH",
            sku.get_border_width_display() if sku.border_width else None,
        )

        # ---------------------------------------------------------
        # Build values for THIS SKU
        # ---------------------------------------------------------

        image_urls = sku.image_urls or []

        image_1 = image_urls[0] if len(image_urls) > 0 else ""
        image_2 = image_urls[1] if len(image_urls) > 1 else ""
        image_3 = image_urls[2] if len(image_urls) > 2 else ""
        image_4 = image_urls[3] if len(image_urls) > 3 else ""
        image_5 = image_urls[4] if len(image_urls) > 4 else ""
        image_6 = image_urls[5] if len(image_urls) > 5 else ""

        values = [
            sku.sku or "",
            sku.id or "",
            "",
            "",
            "Active",
            sku.mrp or "",
            sku.sale_price + 200 if sku.sale_price else "",
            "Seller",
            "instock",
            "2",
            "100",
            "Flipkart",
            "0",
            "0",
            "0",
            "25",
            "20",
            "5",
            "0.400",
            "5407",
            "0",
            "India",
            ", ".join(
                filter(
                    None,
                    [
                        sku.vendor.company if sku.vendor else "",
                        sku.vendor.address if sku.vendor else "",
                        str(sku.vendor.pin) if sku.vendor else "",
                    ],
                )
            ),
            ", ".join(
                filter(
                    None,
                    [
                        sku.vendor.company if sku.vendor else "",
                        sku.vendor.address if sku.vendor else "",
                        str(sku.vendor.pin) if sku.vendor else "",
                    ],
                )
            ),
            "",
            "GST_5",
            "1",
            sku.brand.name if sku.brand else "",
            occasion,
            saree_fabric,
            pattern,
            technique,
            "Synthetic",
            "Women",
            "1",
            "Dry Clean Only",
            f"{float(sku.saree_length or 5.5):g}m",
            float(sku.blouse_length or 0.8),
            "Regular Sari",
            sku.size.size.split()[0].title() if sku.size else "Free",
            "Regular",
            sku.sku or "",
            # COLOR
            color,
            color,
            blouse,
            image_1,
            image_2,
            image_3,
            image_4,
            image_5,
            image_6,
            "",
            "",
            "",
            print_pattern_type,
            border,
            ornamentation,
            blouse_fabric,
            "",
            "",
            "",
            "",
            "No",
            sku.get_transparency_display() if sku.transparency else "",
            sku.get_loom_type_display() if sku.loom_type else "",
            border_width,
            blouse_pattern,
            "Machine",
            "",
            "",
            "0.400",
            "",
            sku.style_description or "",
            "::".join(
                word.strip()
                for word in re.split(
                    r"[,\s]+",
                    sku.key_words or "",
                )
                if word.strip()
            ),
        ]

        # ---------------------------------------------------------
        # Write THIS SKU to Excel
        # ---------------------------------------------------------

        for offset, value in enumerate(values):
            ws.write(
                row,
                col + offset,
                value,
            )

        # Move to next Excel row
        row += 1

    # -------------------------------------------------------------
    # Response
    # -------------------------------------------------------------

    response = HttpResponse(content_type="application/vnd.ms-excel")

    filename = "C_sari_f4d245f65fbb4767_0208-0936FK_REQQQKFLOKT6Q.xls"

    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    wb.save(response)

    return response


@login_required
def Snapdeal_Template(request, sku_list):

    validation_errors = validate_snapdeal_template(sku_list)

    if validation_errors:
        return render(
            request,
            "validation/snapdeal_error.html",
            {"validation_errors": validation_errors},
        )

    template_path = os.path.join(
        settings.BASE_DIR,
        "main",
        "marketplaces",
        "snapdeal",
        "Sdb673_Women_s_Saree_1727_1789917032913.xlsx",
    )
    wb = load_workbook(template_path)

    # Main Snapdeal product sheet
    ws = wb["Women's Saree_1727"]

    # Hidden Snapdeal mandatory/internal sheet
    mandatory_ws = wb["MandatorySheet"]

    # ---------------------------------------------------------
    # SNAPDEAL BRAND DETAILS
    # MandatorySheet!B3 = Snapdeal Brand ID
    # MandatorySheet!B4 = Brand Name
    # ---------------------------------------------------------

    brands = {sku.brand_id: sku.brand for sku in sku_list if sku.brand_id and sku.brand}

    if not brands:
        raise ValueError(
            "Snapdeal export failed: No brand found for the selected SKU(s)."
        )

    # One Snapdeal template should contain only one brand
    if len(brands) > 1:
        brand_names = ", ".join(sorted(brand.name for brand in brands.values()))
        raise ValueError(
            f"Snapdeal export failed: Multiple brands found: {brand_names}. "
            "Please export one brand at a time."
        )

    brand = next(iter(brands.values()))

    if not brand.snapdeal_brand_id:
        raise ValueError(f"Snapdeal Brand ID is missing for brand '{brand.name}'.")

    mandatory_ws["B3"] = str(brand.snapdeal_brand_id).strip()
    mandatory_ws["B4"] = str(brand.name).strip()

    # Remove merged cells from data area
    for merged in list(ws.merged_cells.ranges):
        if merged.min_row >= 5:
            ws.unmerge_cells(str(merged))

    # Start writing from A5
    row = 3
    col = 1

    for sku in sku_list:
        color = get_marketplace_value(
            "SNAPDEAL", "COLOR", sku.color.color if sku.color else None
        )

        blouse = get_marketplace_value(
            "SNAPDEAL", "BLOUSE", sku.get_blouse_display() if sku.blouse else None
        )

        border = get_marketplace_value(
            "SNAPDEAL", "BORDER", sku.get_border_display() if sku.border else None
        )

        saree_fabric = get_marketplace_value(
            "SNAPDEAL",
            "SAREE_FABRIC",
            sku.get_saree_fabric_display() if sku.saree_fabric else None,
        )

        blouse_fabric = get_marketplace_value(
            "SNAPDEAL",
            "BLOUSE_FABRIC",
            sku.get_blouse_fabric_display() if sku.blouse_fabric else None,
        )

        occasion = get_marketplace_value(
            "SNAPDEAL", "OCCASION", sku.get_occasion_display() if sku.occasion else None
        )

        ornamentation = get_marketplace_value(
            "SNAPDEAL",
            "ORNAMENTATION",
            sku.get_ornamentation_display() if sku.ornamentation else None,
        )

        pattern = get_marketplace_value(
            "SNAPDEAL", "PATTERN", sku.get_pattern_display() if sku.pattern else None
        )

        blouse_pattern = get_marketplace_value(
            "SNAPDEAL",
            "BLOUSE_PATTERN",
            sku.get_blouse_pattern_display() if sku.blouse_pattern else None,
        )

        print_pattern_type = get_marketplace_value(
            "SNAPDEAL",
            "PRINT_OR_PATTERN_TYPE",
            sku.get_print_or_pattern_type_display()
            if sku.print_or_pattern_type
            else None,
        )

        technique = get_marketplace_value(
            "SNAPDEAL", "TECHNIQUE", sku.get_type_display() if sku.type else None
        )

        border_width = get_marketplace_value(
            "SNAPDEAL",
            "BORDER_WIDTH",
            sku.get_border_width_display() if sku.border_width else None,
        )
        raw_border_width = sku.border_width
        print("RAW:", repr(raw_border_width))
        print("SNAPDEAL border_width:", repr(border_width))

        image_urls = sku.image_urls or []

        image_1 = image_urls[0] if len(image_urls) > 0 else ""
        image_2 = image_urls[1] if len(image_urls) > 1 else ""
        image_3 = image_urls[2] if len(image_urls) > 2 else ""
        image_4 = image_urls[3] if len(image_urls) > 3 else ""
        image_5 = image_urls[4] if len(image_urls) > 4 else ""
        image_6 = image_urls[5] if len(image_urls) > 5 else ""

        values = [
            sku.id or "",
            sku.sku or "",
            sku.brand.name if sku.brand else "",
            "",
            color,
            saree_fabric,
            blouse,
            technique,
            ", ".join(
                filter(
                    None,
                    [
                        sku.vendor.company if sku.vendor else "",
                        sku.vendor.address if sku.vendor else "",
                        str(sku.vendor.pin) if sku.vendor else "",
                    ],
                )
            ),
            float(sku.saree_length or 5.5),
            float(sku.blouse_length or 0.8),
            "India",
            "Not Applicable",
            ", ".join(
                filter(
                    None,
                    [
                        sku.vendor.company if sku.vendor else "",
                        sku.vendor.address if sku.vendor else "",
                        str(sku.vendor.pin) if sku.vendor else "",
                    ],
                )
            ),
            "1",
            pattern,
            "Pack of 1",
            print_pattern_type,
            "Regular Saree",
            sku.ref_no or "",
            sku.mrp or "",
            (sku.sale_price + 300) if sku.sale_price else "",
            "100",
            "2",
            "5",
            "20",
            "25",
            "0.400",
            image_1,
            image_2,
            image_3,
            image_4,
            image_5,
            image_6,
            "",
            "",
            "",
            "",
            "",
            "",
            sku.style_description or "",
            "",
            "",
            blouse_pattern,
            "",
            "",
            "",
            "",
            blouse_fabric,
            color,  # blouse color
            border,
            "1.08",
            "0.400",
            "Saree",
            "",
            blouse_pattern,
            "",
            "",
            "",
            "",
            occasion,
            border_width,
            # keep remaining values exactly same as your existing list
        ]

        # Write starting from A5
        for index, value in enumerate(values):
            ws.cell(row=row, column=col + index, value=value)

        row += 1

    output = BytesIO()

    wb.save(output)

    output.seek(0)

    template_filename = os.path.basename(template_path)

    filename = template_filename

    response = HttpResponse(
        output.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )

    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    return response


@login_required
def Myntra_Template(request, sku_list):
    validation_errors = validate_myntra_template(sku_list)

    if validation_errors:
        return render(
            request,
            "validation/myntra_error.html",
            {"validation_errors": validation_errors},
        )

    template_path = os.path.join(
        settings.BASE_DIR,
        "main",
        "marketplaces",
        "myntra",
        "Myntra-Sku-Template-2026-08-03.xlsx",
    )

    wb = load_workbook(template_path)

    ws = wb["Sarees"]

    for merged in list(ws.merged_cells.ranges):
        if merged.min_row >= 5:
            ws.unmerge_cells(str(merged))

    row = 3
    col = 1

    for sku in sku_list:
        # -------------------------------
        # Myntra mappings per SKU
        # -------------------------------

        color = get_marketplace_value(
            "MYNTRA",
            "COLOR",
            sku.color.color if sku.color else None,
        )

        blouse = get_marketplace_value(
            "MYNTRA",
            "BLOUSE",
            sku.get_blouse_display() if sku.blouse else None,
        )

        border = get_marketplace_value(
            "MYNTRA",
            "BORDER",
            sku.get_border_display() if sku.border else None,
        )

        saree_fabric = get_marketplace_value(
            "MYNTRA",
            "SAREE_FABRIC",
            sku.get_saree_fabric_display() if sku.saree_fabric else None,
        )

        blouse_fabric = get_marketplace_value(
            "MYNTRA",
            "BLOUSE_FABRIC",
            sku.get_blouse_fabric_display() if sku.blouse else None,
        )

        occasion = get_marketplace_value(
            "MYNTRA",
            "OCCASION",
            sku.get_occasion_display() if sku.occasion else None,
        )

        ornamentation = get_marketplace_value(
            "MYNTRA",
            "ORNAMENTATION",
            sku.get_ornamentation_display() if sku.ornamentation else None,
        )

        pattern = get_marketplace_value(
            "MYNTRA",
            "PATTERN",
            sku.get_pattern_display() if sku.pattern else None,
        )

        blouse_pattern = get_marketplace_value(
            "MYNTRA",
            "BLOUSE_PATTERN",
            sku.get_blouse_pattern_display() if sku.blouse_pattern else None,
        )

        print_pattern_type = get_marketplace_value(
            "MYNTRA",
            "PRINT_OR_PATTERN_TYPE",
            sku.get_print_or_pattern_type_display()
            if sku.print_or_pattern_type
            else None,
        )

        technique = get_marketplace_value(
            "MYNTRA",
            "TECHNIQUE",
            sku.get_type_display() if sku.type else None,
        )

        border_width = get_marketplace_value(
            "MYNTRA",
            "BORDER_WIDTH",
            sku.get_border_width_display() if sku.border_width else None,
        )

        # -------------------------------
        # Excel row data
        # -------------------------------

        size = (
            "Onesize"
            if sku.size and sku.size.size == "Free Size"
            else (sku.size.size if sku.size else "Onesize")
        )

        image_urls = sku.image_urls or []

        image_1 = image_urls[0] if len(image_urls) > 0 else ""
        image_2 = image_urls[1] if len(image_urls) > 1 else ""
        image_3 = image_urls[2] if len(image_urls) > 2 else ""
        image_4 = image_urls[3] if len(image_urls) > 3 else ""
        image_5 = image_urls[4] if len(image_urls) > 4 else ""
        image_6 = image_urls[5] if len(image_urls) > 5 else ""

        values = [
            sku.id or "",
            sku.sku or "",
            sku.ref_no or "",
            sku.sku or "",
            sku.brand.name if sku.brand else "",
            ", ".join(
                filter(
                    None,
                    [
                        sku.vendor.company if sku.vendor else "",
                        sku.vendor.address if sku.vendor else "",
                        str(sku.vendor.pin) if sku.vendor else "",
                    ],
                )
            ),
            ", ".join(
                filter(
                    None,
                    [
                        sku.vendor.company if sku.vendor else "",
                        sku.vendor.address if sku.vendor else "",
                        str(sku.vendor.pin) if sku.vendor else "",
                    ],
                )
            ),
            "",
            "India",
            "",
            "",
            "",
            "",
            "Sarees",
            size,
            size,
            "Yes",
            color,
            "",
            "54075490",
            "",
            sku.mrp or "",
            sku.mrp or "",
            "Adults-Women",
            color,
            "",
            "",
            "Fashion",
            occasion,
            "2026",
            "Spring",
            "",
            "",
            sku.style_description or "",
            "",
            "Dry Clean Only",
            "",
            "",
            "",
            "",
            "",
            technique,
            saree_fabric,
            blouse_fabric,
            blouse,
            pattern,
            print_pattern_type,
            ornamentation,
            border,
            occasion,
            "Dry Clean",
            "",
            "Regular",
            "",
            "NA",
            "Piece",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "1",
            "",
            "",
            "",
            "",
            "",
            image_1,
            image_2,
            image_3,
            image_4,
            image_5,
            image_6,
            "",
        ]

        # Write row
        for offset, value in enumerate(values):
            ws.cell(row=row + 1, column=col + offset + 1, value=value)

        row += 1

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    filename = "myntra_template.xlsx"

    date_str = datetime.now().strftime("%Y-%m-%d")
    new_filename = f"Myntra-Sku-Template-{date_str}{os.path.splitext(filename)[1]}"

    response["Content-Disposition"] = f'attachment; filename="{new_filename}"'

    wb.save(response)

    return response


@login_required
def Meesho_Template(request, sku_list):

    validation_errors = validate_meesho_template(sku_list)

    if validation_errors:
        return render(
            request,
            "validation/meesho_error.html",
            {"validation_errors": validation_errors},
        )

    template_path = os.path.join(
        settings.BASE_DIR,
        "main",
        "marketplaces",
        "meesho",
        "Sarees-10003-EXTERNAL-MeeshoTemplate2PricesENROLMENT.xlsx",
    )

    wb = load_workbook(template_path)

    ws = wb["Sarees-Fill this"]

    for merged in list(ws.merged_cells.ranges):
        if merged.min_row >= 5:
            ws.unmerge_cells(str(merged))

    row = 4
    col = 3

    first_sku_id = sku_list[0].id if sku_list else ""

    for sku in sku_list:
        # -------------------------------
        # Myntra mappings per SKU
        # -------------------------------

        color = get_marketplace_value(
            "MEESHO",
            "COLOR",
            sku.color.color if sku.color else None,
        )

        blouse_color = get_marketplace_value(
            "MEESHO",
            "BLOUSE_COLOR",
            sku.get_blouse_color_display() if sku.blouse_color else None,
        )
        print(
            f"[MEESHO] SKU={sku.sku!r} | "
            f"Raw blouse color={sku.blouse_color!r} | "
            f"Source={sku.get_blouse_color_display()!r} | "
            f"Mapped={blouse_color!r}",
            flush=True,
        )

        blouse = get_marketplace_value(
            "MEESHO",
            "BLOUSE",
            sku.get_blouse_display() if sku.blouse else None,
        )

        border = get_marketplace_value(
            "MEESHO",
            "BORDER",
            sku.get_border_display() if sku.border else None,
        )

        saree_fabric = get_marketplace_value(
            "MEESHO",
            "SAREE_FABRIC",
            sku.get_saree_fabric_display() if sku.saree_fabric else None,
        )

        blouse_fabric = get_marketplace_value(
            "MEESHO",
            "BLOUSE_FABRIC",
            sku.get_blouse_fabric_display() if sku.blouse else None,
        )

        occasion = get_marketplace_value(
            "MEESHO",
            "OCCASION",
            sku.get_occasion_display() if sku.occasion else None,
        )

        ornamentation = get_marketplace_value(
            "MEESHO",
            "ORNAMENTATION",
            sku.get_ornamentation_display() if sku.ornamentation else None,
        )

        pattern = get_marketplace_value(
            "MEESHO",
            "PATTERN",
            sku.get_pattern_display() if sku.pattern else None,
        )

        blouse_pattern = get_marketplace_value(
            "MEESHO",
            "BLOUSE_PATTERN",
            sku.get_blouse_pattern_display() if sku.blouse_pattern else None,
        )

        print_pattern_type = get_marketplace_value(
            "MEESHO",
            "PRINT_OR_PATTERN_TYPE",
            sku.get_print_or_pattern_type_display()
            if sku.print_or_pattern_type
            else None,
        )

        technique = get_marketplace_value(
            "MEESHO",
            "TECHNIQUE",
            sku.get_type_display() if sku.type else None,
        )

        border_width = get_marketplace_value(
            "MEESHO",
            "BORDER_WIDTH",
            sku.get_border_width_display() if sku.border_width else None,
        )

        pallu_details = get_marketplace_value(
            "MEESHO",
            "PALLU_DETAILS",
            sku.get_pallu_details_display() if sku.pallu_details else None,
        )

        # -------------------------------
        # Excel row data
        # -------------------------------

        size = (
            "Onesize"
            if sku.size and sku.size.size == "Free Size"
            else (sku.size.size if sku.size else "Onesize")
        )

        image_urls = sku.image_urls or []

        image_1 = image_urls[0] if len(image_urls) > 0 else ""
        image_2 = image_urls[1] if len(image_urls) > 1 else ""
        image_3 = image_urls[2] if len(image_urls) > 2 else ""
        image_4 = image_urls[3] if len(image_urls) > 3 else ""
        image_5 = image_urls[4] if len(image_urls) > 4 else ""

        values = [
            str(sku.article_type) if sku.article_type else "",
            str(sku.size) if sku.size else "",
            sku.sale_price or "",
            # (sku.sale_price - 10) if sku.sale_price is not None else "",
            "",
            sku.mrp or "",
            # "5",
            # "5407",
            "400",
            "500",
            "India",
            sku.vendor.company if sku.vendor else "",
            ", ".join(
                filter(
                    None,
                    [
                        sku.vendor.address if sku.vendor else "",
                    ],
                )
            ),
            str(sku.vendor.pin) if sku.vendor else "",
            sku.vendor.company if sku.vendor else "",
            ", ".join(
                filter(
                    None,
                    [
                        sku.vendor.address if sku.vendor else "",
                    ],
                )
            ),
            str(sku.vendor.pin) if sku.vendor else "",
            sku.vendor.company if sku.vendor else "",
            ", ".join(
                filter(
                    None,
                    [
                        sku.vendor.address if sku.vendor else "",
                    ],
                )
            ),
            str(sku.vendor.pin) if sku.vendor else "",
            blouse,
            border,
            blouse_color,
            str(sku.article_type) if sku.article_type else "",
            blouse,
            "Single",
            print_pattern_type,
            saree_fabric,
            "No" if str(sku.transparency).lower() == "no" else "Yes",
            technique,
            float(sku.blouse_length or 0.8),
            float(sku.saree_length or 5.5),
            image_1,
            image_2,
            image_3,
            image_4,
            sku.sku,
            sku.sku or "",
            sku.brand.name if sku.brand else "",
            # sku.id or "",
            first_sku_id,
            sku.style_description or "",
            blouse_color,
            blouse_fabric,
            blouse_pattern,
            border_width,
            sku.brand.name if sku.brand else "",
            sku.get_loom_type_display() if sku.loom_type else None,
            occasion,
            ornamentation,
            pallu_details,
            pattern,
        ]

        # Write row
        for offset, value in enumerate(values):
            ws.cell(row=row + 1, column=col + offset + 1, value=value)

        row += 1

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    response["Content-Disposition"] = (
        'attachment; filename="Sarees-10003-EXTERNAL-MeeshoTemplate2PricesGSTIN.xlsx"'
    )

    wb.save(response)

    return response


@login_required
def Mysmme_Template(request, sku_list):
    validation_errors = validate_mysmme_template(sku_list)

    if validation_errors:
        return render(
            request,
            "validation/mysmme_error.html",
            {"validation_errors": validation_errors},
        )

    template_path = os.path.join(
        settings.BASE_DIR,
        "main",
        "marketplaces",
        "mysmme",
        "saree-product-import-template.xlsx",
    )

    wb = load_workbook(template_path)

    ws = wb["Saree-Fill-This"]

    for merged in list(ws.merged_cells.ranges):
        if merged.min_row >= 5:
            ws.unmerge_cells(str(merged))

    row = 1
    col = 0

    for sku in sku_list:
        # -------------------------------
        # Myntra mappings per SKU
        # -------------------------------

        color = get_marketplace_value(
            "MYSMME",
            "COLOR",
            sku.color.color if sku.color else None,
        )

        blouse = get_marketplace_value(
            "MYSMME",
            "BLOUSE",
            sku.get_blouse_display() if sku.blouse else None,
        )

        border = get_marketplace_value(
            "MYSMME",
            "BORDER",
            sku.get_border_display() if sku.border else None,
        )

        saree_fabric = get_marketplace_value(
            "MYSMME",
            "SAREE_FABRIC",
            sku.get_saree_fabric_display() if sku.saree_fabric else None,
        )

        blouse_fabric = get_marketplace_value(
            "MYSMME",
            "BLOUSE_FABRIC",
            sku.get_blouse_fabric_display() if sku.blouse else None,
        )

        occasion = get_marketplace_value(
            "MYSMME",
            "OCCASION",
            sku.get_occasion_display() if sku.occasion else None,
        )

        ornamentation = get_marketplace_value(
            "MYSMME",
            "ORNAMENTATION",
            sku.get_ornamentation_display() if sku.ornamentation else None,
        )

        pattern = get_marketplace_value(
            "MYSMME",
            "PATTERN",
            sku.get_pattern_display() if sku.pattern else None,
        )

        blouse_pattern = get_marketplace_value(
            "MYSMME",
            "BLOUSE_PATTERN",
            sku.get_blouse_pattern_display() if sku.blouse_pattern else None,
        )

        technique = get_marketplace_value(
            "MYSMME",
            "TECHNIQUE",
            sku.get_type_display() if sku.type else None,
        )

        border_width = get_marketplace_value(
            "MYSMME",
            "BORDER_WIDTH",
            sku.get_border_width_display() if sku.border_width else None,
        )

        # -------------------------------
        # Excel row data
        # -------------------------------

        size = (
            (
                "Onesize"
                if sku.size and sku.size.size == "Free Size"
                else (sku.size.size if sku.size else "Onesize")
            ),
        )
        pallu_details = get_marketplace_value(
            "MEESHO",
            "PALLU_DETAILS",
            sku.get_pallu_details_display() if sku.pallu_details else None,
        )

        # Product images from image_urls JSON list
        image_urls = sku.image_urls or []

        image_1 = image_urls[0] if len(image_urls) > 0 else ""
        image_2 = image_urls[1] if len(image_urls) > 1 else ""
        image_3 = image_urls[2] if len(image_urls) > 2 else ""
        image_4 = image_urls[3] if len(image_urls) > 3 else ""
        image_5 = image_urls[4] if len(image_urls) > 4 else ""

        values = [
            sku.sku or "",
            sku.sku or "",
            sku.id or "",
            sku.style_description or "",
            sku.style_description or "",
            sku.brand.name if sku.brand else "",
            "",
            color,
            "",
            "Womens",
            "",
            sku.sale_price or "",
            sku.sale_price or "",
            sku.mrp or "",
            "5",
            "5407",
            "0.500",
            "1",
            "India",
            "Sarees",
            "100",
            sku.vendor.company if sku.vendor else "",
            ", ".join(
                filter(
                    None,
                    [
                        sku.vendor.address if sku.vendor else "",
                    ],
                )
            ),
            str(sku.vendor.pin) if sku.vendor else "",
            sku.vendor.company if sku.vendor else "",
            ", ".join(
                filter(
                    None,
                    [
                        sku.vendor.address if sku.vendor else "",
                    ],
                )
            ),
            str(sku.vendor.pin) if sku.vendor else "",
            sku.vendor.company if sku.vendor else "",
            ", ".join(
                filter(
                    None,
                    [
                        sku.vendor.address if sku.vendor else "",
                    ],
                )
            ),
            str(sku.vendor.pin) if sku.vendor else "",
            blouse,
            color,
            blouse_fabric,
            pattern,
            "0.8",
            border,
            border_width,
            "",
            print_pattern_type,
            pattern,
            saree_fabric,
            "5.5",
            "No",
            technique,
            "Powerloom",
            occasion,
            ornamentation,
            pallu_details,
            "",
            "",
            image_1,
            image_2,
            image_3,
            image_4,
            image_5,
        ]

        # Write row
        for offset, value in enumerate(values):
            ws.cell(row=row + 1, column=col + offset + 1, value=value)

        row += 1

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    filename = "mysmme_template.xlsx"

    date_str = datetime.now().strftime("%Y-%m-%d")
    new_filename = f"MYSMME-Sku-Template-{date_str}{os.path.splitext(filename)[1]}"

    response["Content-Disposition"] = f'attachment; filename="{new_filename}"'

    wb.save(response)

    return response


from django.contrib.auth.decorators import login_required


@login_required
def Nykaa_Template(request, sku_list):

    # -----------------------------------
    # 1. Validate SKU data
    # -----------------------------------

    validation_errors = validate_nykaa_template(sku_list)

    if validation_errors:
        return render(
            request,
            "validation/nykaa_error.html",
            {
                "validation_errors": validation_errors,
            },
        )

    # -----------------------------------
    # 2. Nykaa XLSM template path
    # -----------------------------------

    template_path = os.path.join(
        settings.BASE_DIR,
        "main",
        "marketplaces",
        "nykaa",
        "sarees__generated.xlsm",
    )

    if not os.path.isfile(template_path):
        return HttpResponse(
            f"Nykaa template not found: {template_path}",
            status=404,
        )

    # -----------------------------------
    # 3. Open XLSM workbook
    # -----------------------------------

    try:
        wb = load_workbook(
            template_path,
            keep_vba=True,
        )

    except Exception as exc:
        return HttpResponse(
            f"Unable to open Nykaa XLSM template: {exc}",
            status=400,
        )

    # -----------------------------------
    # 4. Select worksheet
    # -----------------------------------

    sheet_name = "Sarees"

    if sheet_name not in wb.sheetnames:
        return HttpResponse(
            f"Worksheet not found: {sheet_name}. Available worksheets: {wb.sheetnames}",
            status=400,
        )

    ws = wb[sheet_name]

    start_row = 4

    for row_number, sku in enumerate(
        sku_list,
        start=start_row,
    ):
        color = get_marketplace_value(
            "NYKAA",
            "COLOR",
            sku.color.color if sku.color else None,
        )

        blouse = get_marketplace_value(
            "NYKAA",
            "BLOUSE",
            sku.get_blouse_display() if sku.blouse else None,
        )

        border = get_marketplace_value(
            "NYKAA",
            "BORDER",
            sku.get_border_display() if sku.border else None,
        )

        saree_fabric = get_marketplace_value(
            "NYKAA",
            "SAREE_FABRIC",
            sku.get_saree_fabric_display() if sku.saree_fabric else None,
        )

        blouse_fabric = get_marketplace_value(
            "NYKAA",
            "BLOUSE_FABRIC",
            sku.get_blouse_fabric_display() if sku.blouse_fabric else None,
        )

        occasion = get_marketplace_value(
            "NYKAA",
            "OCCASION",
            sku.get_occasion_display() if sku.occasion else None,
        )

        ornamentation = get_marketplace_value(
            "NYKAA",
            "ORNAMENTATION",
            sku.get_ornamentation_display() if sku.ornamentation else None,
        )

        pattern = get_marketplace_value(
            "NYKAA",
            "PATTERN",
            sku.get_pattern_display() if sku.pattern else None,
        )

        blouse_pattern = get_marketplace_value(
            "NYKAA",
            "BLOUSE_PATTERN",
            sku.get_blouse_pattern_display() if sku.blouse_pattern else None,
        )

        print_pattern_type = get_marketplace_value(
            "NYKAA",
            "PRINT_OR_PATTERN_TYPE",
            sku.get_print_or_pattern_type_display()
            if sku.print_or_pattern_type
            else None,
        )

        technique = get_marketplace_value(
            "NYKAA",
            "TECHNIQUE",
            sku.get_type_display() if sku.type else None,
        )

        border_width = get_marketplace_value(
            "NYKAA",
            "BORDER_WIDTH",
            sku.get_border_width_display() if sku.border_width else None,
        )

        pallu_details = get_marketplace_value(
            "NYKAA",
            "PALLU_DETAILS",
            sku.get_pallu_details_display() if sku.pallu_details else None,
        )

        # -----------------------------------
        # 7. Product image URLs
        # -----------------------------------

        image_urls = sku.image_urls or []

        image_1 = image_urls[0] if len(image_urls) > 0 else ""
        image_2 = image_urls[1] if len(image_urls) > 1 else ""
        image_3 = image_urls[2] if len(image_urls) > 2 else ""
        image_4 = image_urls[3] if len(image_urls) > 3 else ""
        image_5 = image_urls[4] if len(image_urls) > 4 else ""
        image_6 = image_urls[4] if len(image_urls) > 5 else ""

        # -----------------------------------
        # 8. Vendor information
        # -----------------------------------

        vendor_company = sku.vendor.company if sku.vendor else ""

        vendor_address = sku.vendor.address if sku.vendor else ""

        vendor_pin = (
            str(sku.vendor.pin) if sku.vendor and sku.vendor.pin is not None else ""
        )

        # -----------------------------------
        # 9. SKU row data
        # -----------------------------------
        # Preserving your original 55-column
        # values list and column order.

        values = [
            sku.sku or "",
            "Women",
            "Nyri",
            sku.sku or "",
            sku.style_description or "",
            sku.style_description or "",
            float(sku.sale_price or 0),
            color,
            "India",
            vendor_company,
            vendor_address,
            "Free Size",
            "",
            "Single",
            "",
            occasion,
            "Spring/Summer 2027",
            "Dry Clean Only",
            "2",
            "5407",
            "1 Saree and 1 Blouse",
            "1N",
            saree_fabric,
            "",
            print_pattern_type,
            "",
            pattern,
            "",
            "",
            "",
            blouse,
            technique,
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            image_1,
            image_2,
            image_3,
            image_4,
            image_5,
            image_6,
            "",
            "",
            "",
            "",
            round(
                float(sku.mrp or 0) * 0.72,
            ),
            round(
                float(sku.mrp or 0),
            ),
        ]

        # -----------------------------------
        # 10. Write values to XLSM worksheet
        # -----------------------------------

        for col_number, value in enumerate(
            values,
            start=1,
        ):
            ws.cell(
                row=row_number,
                column=col_number,
                value=value if value is not None else "",
            )

    # -----------------------------------
    # 11. Prepare XLSM download
    # -----------------------------------

    date_str = datetime.now().strftime("%Y-%m-%d")

    filename = f"Nykaa-Sku-Template-{date_str}.xlsm"

    response = HttpResponse(
        content_type=("application/vnd.ms-excel.sheet.macroEnabled.12")
    )

    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    # -----------------------------------
    # 12. Save workbook directly to response
    # -----------------------------------

    wb.save(response)

    wb.close()

    return response


MAX_IMAGES = 5
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB

ALLOWED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
}


def upload_sku_images(request, sku_id):

    sku = get_object_or_404(SKU, id=id)

    if request.method == "POST":
        # Get all selected files
        uploaded_images = request.FILES.getlist("images")

        if not uploaded_images:
            messages.error(request, "Please select at least one image.")
            return redirect("upload_sku_images", id=sku.id)

        # Existing images
        existing_images = sku.image_urls or []

        # Check total image count
        if len(existing_images) + len(uploaded_images) > MAX_IMAGES:
            messages.error(request, f"You can upload maximum {MAX_IMAGES} images.")

            return redirect("upload_sku_images", id=sku.id)

        saved_images = list(existing_images)

        for image in uploaded_images:
            # ==========================
            # Validate file extension
            # ==========================
            extension = os.path.splitext(image.name)[1].lower()

            if extension not in ALLOWED_EXTENSIONS:
                messages.error(request, f"{image.name} is not a supported image.")

                continue

            # ==========================
            # Validate file size
            # ==========================
            if image.size > MAX_FILE_SIZE:
                messages.error(request, f"{image.name} is larger than 5 MB.")

                continue

            # ==========================
            # Generate unique filename
            # ==========================
            filename = f"{uuid.uuid4().hex}{extension}"

            # S3 object key
            file_path = f"sku_images/{sku.id}/{filename}"

            # ==========================
            # Upload to S3
            # ==========================
            saved_path = default_storage.save(file_path, image)

            # IMPORTANT:
            # Store S3 key instead of temporary URL
            saved_images.append(saved_path)

        # ==========================
        # Save keys in SKU
        # ==========================
        sku.image_urls = saved_images
        sku.save(update_fields=["image_urls"])

        messages.success(
            request, f"{len(uploaded_images)} image(s) processed successfully."
        )

        return redirect("upload_sku_images", id=sku.id)

    # Generate URLs for displaying existing images.
    # For private S3 these will normally be temporary signed URLs.
    images = []

    for image_key in sku.image_urls or []:
        try:
            image_url = default_storage.url(image_key)

            images.append(
                {
                    "key": image_key,
                    "url": image_url,
                }
            )

        except Exception:
            pass

    context = {
        "sku": sku,
        "images": images,
        "max_images": MAX_IMAGES,
    }

    return render(request, "bag/sku/upload_images.html", context)


from django.contrib.admin.views.decorators import staff_member_required
from django.views.decorators.http import require_POST


@staff_member_required
@require_POST
def meesho_stock_zero(request, sku_id):
    product = get_object_or_404(SKU, id=sku_id)

    meesho_url = meesho_inventory_url(product.sku)

    return render(
        request,
        "main/meesho_redirect.html",
        {
            "sku": product.sku,
            "meesho_url": meesho_url,
        },
    )


MEESHO_SERVICE_ID = "dvlib"


def meesho_inventory_url(sku):
    return (
        "https://supplier.meesho.com/panel/v3/new/"
        f"services/{MEESHO_SERVICE_ID}/inventory/search"
        f"?query={quote(sku, safe='')}&type=product"
    )


# OCTO marketplace dashboard
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum

from accounts.models import Profile
from main.models import (
    MarketplaceAccount,
    MarketplaceOrder,
)


@login_required
def octo_dashboard(request):
    from datetime import date

    from django.http import HttpResponseNotAllowed

    from django.db.models import Count, Sum, Q
    from main.models import (
        MarketplaceOrder,
        MarketplaceOrderItem,
        MarketplaceImportBatch,
    )

    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD"])

    is_admin, accounts = octo_report_account_scope(request.user)

    account_options = accounts

    marketplace_options = list(
        accounts.order_by("marketplace")
        .values_list("marketplace", flat=True)
        .distinct()
    )

    selected_marketplace = request.GET.get("marketplace", "")

    selected_account = request.GET.get("account", "")

    selected_company = request.GET.get("company", "")

    date_from_text = request.GET.get("date_from", "")

    date_to_text = request.GET.get("date_to", "")

    company_options = list(
        accounts.order_by("seller__company", "seller_id")
        .values(
            "seller_id",
            "seller__company",
        )
        .distinct()
    )

    date_from = None
    date_to = None
    filter_error = ""

    def parse_positive_id(value, label):

        if not value.isascii() or not value.isdigit() or len(value) > 19:
            raise ValueError(f"Invalid {label}.")

        result = int(value)

        if not 0 < result <= 9223372036854775807:
            raise ValueError(f"Invalid {label}.")

        return result

    def parse_date(value, label):

        if not value:
            return None

        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            raise ValueError(f"Invalid {label}. Use YYYY-MM-DD.")

        if parsed.isoformat() != value:
            raise ValueError(f"Invalid {label}. Use YYYY-MM-DD.")

        return parsed

    try:
        if selected_company:
            company_id = parse_positive_id(selected_company, "company")

            accounts = accounts.filter(seller_id=company_id)

            if not accounts.exists():
                raise ValueError("Company unavailable.")

        if selected_marketplace:
            if selected_marketplace not in marketplace_options:
                raise ValueError("Invalid marketplace.")

            accounts = accounts.filter(marketplace=selected_marketplace)

        if selected_account:
            account_id = parse_positive_id(selected_account, "account")

            accounts = accounts.filter(pk=account_id)

            if not accounts.exists():
                raise ValueError("Account unavailable for selected filters.")

        date_from = parse_date(date_from_text, "start date")

        date_to = parse_date(date_to_text, "end date")

        if date_from and date_to and date_from > date_to:
            raise ValueError("Start date must be before or equal to end date.")

    except (ValueError, OverflowError) as exc:
        filter_error = str(exc)
        accounts = accounts.none()

        date_from = None
        date_to = None

    orders = MarketplaceOrder.objects.filter(
        marketplace_account__in=accounts
    )

    if date_from:
        orders = orders.filter(order_date__date__gte=date_from)

    if date_to:
        orders = orders.filter(order_date__date__lte=date_to)

    items = MarketplaceOrderItem.objects.filter(
        order__in=orders
    )

    if request.GET.get("export") == "unmapped_skus":
        from main.services.octo_unmapped_skus import export_unmapped_skus
        return export_unmapped_skus(items)

    total_orders = orders.count()

    total_units = items.aggregate(
        total=Sum("quantity")
    )["total"] or 0

    status_totals = {
        row["status"]: row["units"] or 0
        for row in items.values("status").annotate(
            units=Sum("quantity")
        )
    }

    status_groups = [
        ("Pending", ["created", "confirmed"]),
        ("Ready to Ship", ["ready_to_ship"]),
        ("Shipped", ["shipped"]),
        ("Delivered", ["delivered"]),
        ("Cancelled", ["cancelled"]),
        ("RTO", [
            "rto_initiated",
            "rto_complete",
            "rto_locked",
            "rto_ofd",
            "rto_delivery_failed",
        ]),
        ("Customer Return", ["customer_return"]),
        ("Lost", ["lost"]),
    ]

    status_cards = []
    grouped_statuses = set()

    for label, statuses in status_groups:
        grouped_statuses.update(statuses)

        status_cards.append({
            "label": label,
            "units": sum(
                status_totals.get(status, 0)
                for status in statuses
            ),
        })

    status_cards.append({
        "label": "Unknown / Other",
        "units": sum(
            units
            for status, units in status_totals.items()
            if status not in grouped_statuses
        ),
    })

    marketplace_summary = list(
        orders.values(
            "marketplace_account__marketplace"
        ).annotate(
            order_count=Count("id", distinct=True),
            units=Sum("items__quantity", default=0),
            delivered=Sum("items__quantity", filter=Q(items__status="delivered"), default=0),
            cancelled=Sum("items__quantity", filter=Q(items__status="cancelled"), default=0),
            rto=Sum("items__quantity", filter=Q(items__status__in=(
                "rto_initiated", "rto_complete", "rto_locked", "rto_ofd", "rto_delivery_failed",
            )), default=0),
        ).order_by(
            "-order_count"
        )
    )

    recent_reports = (
        MarketplaceImportBatch.objects.filter(
            marketplace_account__in=accounts,
            report_type=MarketplaceImportBatch.ReportType.ORDERS,
        )
        .select_related(
            "marketplace_account",
            "marketplace_account__seller",
        )
        .order_by("-created_at", "-pk")[:10]
    )

    from main.services.octo_order_analytics import order_dashboard_analytics

    context = {
        "unmapped_order_lines": items.filter(internal_sku__isnull=True).count(),
        **order_dashboard_analytics(items, total_units, status_cards),
        "is_octo_admin": is_admin,
        "account_options": account_options,
        "marketplace_options": marketplace_options,
        "company_options": company_options,
        "selected_marketplace": selected_marketplace,
        "selected_account": selected_account,
        "selected_company": selected_company,
        "date_from": date_from_text,
        "date_to": date_to_text,
        "filter_error": filter_error,
        "total_orders": total_orders,
        "total_units": total_units,
        "status_cards": status_cards,
        "marketplace_summary": marketplace_summary,
        "recent_reports": recent_reports,
    }

    return render(
        request,
        "octo/order_dashboard.html",
        context,
    )


@login_required
def octo_marketplace_accounts(request, account_id=None):
    from django import forms
    from django.db import IntegrityError

    user = request.user

    is_admin = user.is_superuser or user.groups.filter(name="Admin").exists()

    accounts = MarketplaceAccount.objects.select_related(
        "seller", "seller__user"
    ).order_by("marketplace", "account_name", "id")

    suppliers = (
        Profile.objects.filter(
            user_role="Supplier",
            is_active=True,
            is_approved=True,
            user__is_active=True,
        )
        .select_related("user")
        .order_by("company", "id")
    )

    if request.method not in ("GET", "HEAD", "POST"):
        from django.http import HttpResponseNotAllowed

        return HttpResponseNotAllowed(["GET", "HEAD", "POST"])

    if not is_admin:
        profile = suppliers.filter(user=user).first()

        if profile is None:
            raise PermissionDenied

        accounts = accounts.filter(seller=profile)

        if request.method == "POST":
            raise PermissionDenied

    class MarketplaceAccountForm(forms.ModelForm):
        class Meta:
            model = MarketplaceAccount
            fields = [
                "seller",
                "marketplace",
                "seller_account_id",
                "account_name",
                "is_active",
            ]

            widgets = {
                "seller": forms.Select(attrs={"class": "form-select"}),
                "marketplace": forms.Select(attrs={"class": "form-select"}),
                "seller_account_id": forms.TextInput(
                    attrs={
                        "class": "form-control",
                        "placeholder": "Marketplace seller ID",
                    }
                ),
                "account_name": forms.TextInput(
                    attrs={
                        "class": "form-control",
                        "placeholder": "Account display name",
                    }
                ),
                "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            }

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)

            self.fields["seller"].queryset = suppliers

            self.fields["seller"].label_from_instance = lambda obj: (
                obj.company or obj.user.get_username()
            )

            self.fields["seller"].label = "Seller / Company"
            self.fields["seller_account_id"].label = "Seller Account ID"
            self.fields["account_name"].label = "Account Name"
            self.fields["is_active"].label = "Active account"

    editing_account = None

    if account_id is not None:
        if not is_admin:
            raise PermissionDenied

        editing_account = get_object_or_404(
            MarketplaceAccount,
            pk=account_id,
        )

    form = None

    if is_admin:

        def build_form(instance=None):
            form = MarketplaceAccountForm(
                request.POST if request.method == "POST" else None,
                instance=instance,
            )

            if instance is not None:
                form.fields["seller"].queryset = (
                    suppliers | Profile.objects.filter(pk=instance.seller_id)
                ).distinct()

                if octo_account_has_records(instance):
                    for name in [
                        "seller",
                        "marketplace",
                        "seller_account_id",
                    ]:
                        form.fields[name].disabled = True

            return form

        if request.method == "POST":
            try:
                with transaction.atomic():
                    if editing_account is not None:
                        editing_account = get_object_or_404(
                            MarketplaceAccount.objects.select_for_update(),
                            pk=account_id,
                        )

                    form = build_form(editing_account)

                    if form.is_valid():
                        form.save()

                        messages.success(
                            request,
                            "Marketplace account updated successfully."
                            if account_id is not None
                            else "Marketplace account created successfully.",
                        )

                        return redirect("octo_marketplace_accounts")

            except IntegrityError:
                form = build_form(editing_account)
                form.is_valid()
                form.add_error(
                    None,
                    "Unable to save account. The seller account may already exist.",
                )

        else:
            form = build_form(editing_account)

    return render(
        request,
        "octo/accounts.html",
        {
            "is_octo_admin": is_admin,
            "accounts": accounts,
            "form": form,
            "account_count": accounts.count(),
            "editing_account": editing_account,
        },
    )


def octo_account_has_records(account):
    return (
        account.orders.exists()
        or account.settlements.exists()
        or account.import_batches.exists()
    )


@login_required
@admin_only
def octo_account_action(request, account_id):
    from django.db.models.deletion import ProtectedError
    from django.http import HttpResponseNotAllowed

    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    action = request.POST.get("action")

    if action not in ("activate", "deactivate", "delete"):
        messages.error(request, "Invalid account action.")
        return redirect("octo_marketplace_accounts")

    try:
        with transaction.atomic():
            account = get_object_or_404(
                MarketplaceAccount.objects.select_for_update(),
                pk=account_id,
            )

            if action == "delete":
                if octo_account_has_records(account):
                    messages.error(
                        request,
                        "This account contains historical records. "
                        "Deactivate it instead of deleting it.",
                    )
                else:
                    account.delete()
                    messages.success(
                        request,
                        "Marketplace account deleted successfully.",
                    )

            elif action == "activate":
                account.is_active = True
                account.save(update_fields=["is_active"])
                messages.success(request, "Account activated.")

            elif action == "deactivate":
                account.is_active = False
                account.save(update_fields=["is_active"])
                messages.success(request, "Account deactivated.")

    except ProtectedError:
        messages.error(
            request,
            "This account has linked records and cannot be deleted.",
        )

    return redirect("octo_marketplace_accounts")


# ==========================================================
# OCTO UNIVERSAL REPORT MANAGEMENT
# ==========================================================


def octo_report_account_scope(user):
    if not user.is_authenticated or not user.is_active:
        raise PermissionDenied

    is_admin = user.is_superuser or user.groups.filter(name="Admin").exists()

    accounts = MarketplaceAccount.objects.select_related(
        "seller", "seller__user"
    ).order_by("marketplace", "account_name", "id")

    if not is_admin:
        profile = Profile.objects.filter(
            user=user,
            user_role="Supplier",
            is_active=True,
            is_approved=True,
            user__is_active=True,
        ).first()

        if profile is None:
            raise PermissionDenied

        accounts = accounts.filter(seller=profile)

    return is_admin, accounts


@transaction.non_atomic_requests
@login_required
def octo_reports(request):
    import logging

    from django import forms
    from django.db.models import OuterRef, Subquery
    from django.http import HttpResponseNotAllowed
    from django.utils import timezone

    from main.models import (
        MarketplaceImportBatch,
        MarketplaceProcessingRun,
    )
    from main.services.octo_order_processing import (
        PROCESSORS,
        OrderProcessingError,
        preview_order_processing,
        process_order_reports,
    )
    from main.services.octo_report_version import (
        ReportVersionError,
        normalize_report_timestamp,
        REPORT_TIMEZONE,
    )
    from main.services.octo_raw_import import (
        MAX_FILE_SIZE,
        DuplicateReportError,
        RawImportError,
        import_marketplace_report,
    )

    if request.method not in ("GET", "HEAD", "POST"):
        return HttpResponseNotAllowed(["GET", "HEAD", "POST"])

    is_admin, accounts = octo_report_account_scope(request.user)

    def process_stored_report(batch):

        if not accounts.filter(pk=batch.marketplace_account_id).exists():
            raise PermissionDenied

        if not request.user.is_authenticated or not request.user.is_active:
            raise PermissionDenied

        if (
            batch.report_type != "orders"
            or batch.status != "completed"
            or not batch.marketplace_account.is_active
            or batch.marketplace_account.marketplace not in PROCESSORS
        ):
            messages.warning(
                request,
                "This report is not eligible for order processing.",
            )
            return

        if batch.processing_runs.filter(status="completed").exists():
            messages.info(
                request,
                f"Report #{batch.pk} is already processed.",
            )
            return

        processor = PROCESSORS[batch.marketplace_account.marketplace]

        started_at = timezone.now()

        try:
            preview = preview_order_processing(batch.pk)

            if preview["failed_rows"] or preview["conflicting_rows"]:
                raise OrderProcessingError(
                    "Report contains invalid or conflicting order rows."
                )

            if not preview["valid_rows"]:
                messages.info(
                    request,
                    f"Report #{batch.pk} contains no order data rows.",
                )
                return

            result = process_order_reports(
                account_id=batch.marketplace_account_id,
                batch_ids=[batch.pk],
                processed_by=request.user,
            )

        except Exception as exc:
            logging.getLogger(__name__).exception(
                "OCTO order processing failed for batch %s",
                batch.pk,
            )

            error_message = (
                str(exc)[:1000]
                if isinstance(exc, OrderProcessingError)
                else "Order processing failed. Check server logs."
            )

            MarketplaceProcessingRun.objects.create(
                import_batch=batch,
                processor_name=processor.PROCESSOR_NAME,
                processor_version=processor.PROCESSOR_VERSION,
                status="failed",
                processed_by=request.user,
                started_at=started_at,
                completed_at=timezone.now(),
                error_details=[{"error": error_message}],
                processing_metadata={
                    "mode": "report_upload_processing",
                },
            )

            messages.error(
                request,
                f"Report #{batch.pk} is stored, but processing failed. {error_message}",
            )

        else:
            if result.get("already_processed_reports", 0):
                messages.info(
                    request,
                    f"Report #{batch.pk} was already processed. "
                    "No duplicate records were created.",
                )
            else:
                messages.success(
                    request,
                    f"Report #{batch.pk} processed successfully. "
                    f"Orders: "
                    f"{result.get('created_orders', 0)} new, "
                    f"{result.get('updated_orders', 0)} updated. "
                    f"Order items: "
                    f"{result.get('created_items', 0)} new, "
                    f"{result.get('updated_items', 0)} updated, "
                    f"{result.get('unchanged_items', 0)} unchanged. "
                    f"{result.get('created_observations', 0)} "
                    "historical observations recorded.",
                )

    # Manual processing / retry of an existing report.
    if request.method == "POST" and request.POST.get("action") == "process_report":
        if not request.user.is_authenticated or not request.user.is_active:
            raise PermissionDenied

        from django.shortcuts import get_object_or_404

        batch_id = request.POST.get("batch_id", "")

        if (
            not batch_id.isascii()
            or not batch_id.isdigit()
            or len(batch_id) > 19
            or not 0 < int(batch_id) <= 9223372036854775807
        ):
            messages.error(request, "Invalid report ID.")
            return redirect("octo_reports")

        batch = get_object_or_404(
            MarketplaceImportBatch.objects.select_related("marketplace_account"),
            pk=int(batch_id),
            marketplace_account__in=accounts,
            report_type="orders",
        )

        process_stored_report(batch)
        return redirect("octo_reports")

    class ReportUploadForm(forms.Form):
        marketplace_account = forms.ModelChoiceField(
            queryset=MarketplaceAccount.objects.none(),
            widget=forms.Select(attrs={"class": "form-select"}),
            label="Marketplace Account",
        )

        report_type = forms.ChoiceField(
            choices=[
                ("auto", "Auto-detect Order Report"),
                ("orders", "Order Report"),
            ],
            initial="auto",
            widget=forms.Select(attrs={"class": "form-select"}),
        )


        period_start = forms.DateField(
            required=False,
            label="Period From",
            widget=forms.DateInput(
                attrs={
                    "class": "form-control",
                    "type": "date",
                }
            ),
        )

        period_end = forms.DateField(
            required=False,
            label="Period To",
            widget=forms.DateInput(
                attrs={
                    "class": "form-control",
                    "type": "date",
                }
            ),
        )

        report_file = forms.FileField(
            label="Order Report File",
            widget=forms.ClearableFileInput(
                attrs={
                    "class": "form-control",
                    "accept": ".xlsx,.xls,.xlsm,.csv,.tsv,.txt",
                }
            ),
        )

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)

            self.fields["marketplace_account"].queryset = accounts.filter(
                is_active=True
            )

            self.fields["marketplace_account"].label_from_instance = lambda obj: (
                f"{obj.get_marketplace_display()} | "
                f"{obj.seller.company or obj.seller.user.username} | "
                f"{obj.account_name} | "
                f"{obj.seller_account_id}"
            )

            self.fields["report_type"].choices = [
                ("auto", "Auto-detect Order Report"),
                ("orders", "Order Report"),
            ]


        def clean_report_file(self):
            uploaded_file = self.cleaned_data["report_file"]

            if uploaded_file.size > MAX_FILE_SIZE:
                raise forms.ValidationError("Maximum file size is 50 MB.")

            return uploaded_file

        def clean(self):
            cleaned = super().clean()

            account = cleaned.get("marketplace_account")
            report_file = cleaned.get("report_file")
            if account and report_file:
                from main.services.octo_report_timestamp import auto_report_version
                try:
                    cleaned["report_generated_at"] = normalize_report_timestamp(
                        auto_report_version(account.marketplace, report_file.name)
                    )
                    import re
                    from datetime import date
                    dates = re.findall(r"\d{4}-\d{2}-\d{2}", report_file.name)
                    period = dates[:2] if account.marketplace == "MEESHO" else dates[-2:]
                    for key, value in zip(("period_start", "period_end"), period):
                        if not cleaned.get(key):
                            cleaned[key] = date.fromisoformat(value)
                except (ValueError, ReportVersionError) as exc:
                    self.add_error("report_file", str(exc))

            start = cleaned.get("period_start")
            end = cleaned.get("period_end")

            if start and end and start > end:
                self.add_error(
                    "period_end",
                    "End date cannot be before start date.",
                )

            return cleaned

    form = ReportUploadForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
    )

    with timezone.override(REPORT_TIMEZONE):
        upload_is_valid = (
            request.method == "POST" and form.is_valid()
        )

    if upload_is_valid:
        data = form.cleaned_data

        try:
            from main.services.octo_raw_import import (
                find_completed_order_report_duplicate,
            )

            existing_batch = find_completed_order_report_duplicate(
                data["marketplace_account"],
                data["report_file"],
            )

            if existing_batch is not None:
                from django.contrib import messages as upload_messages
                from django.shortcuts import redirect as upload_redirect

                upload_messages.success(
                    request,
                    f"Report already imported successfully "
                    f"(Batch #{existing_batch.pk}). "
                    f"No duplicate orders were created."
                )

                return upload_redirect(request.path)

            batch = import_marketplace_report(
                marketplace_account=data["marketplace_account"],
                uploaded_file=data["report_file"],
                uploaded_by=request.user,
                report_type=data["report_type"],
                period_start=data["period_start"],
                period_end=data["period_end"],
                orders_only=True,
                report_generated_at=data["report_generated_at"],
                report_version_source="filename",
                enforce_report_version=True,
            )

        except DuplicateReportError:
            form.add_error(
                "report_file",
                "This report has already been uploaded "
                "for the selected marketplace account.",
            )

        except RawImportError as exc:
            form.add_error("report_file", str(exc))

        except Exception:
            logging.getLogger(__name__).exception("OCTO report import failed")

            form.add_error(
                "report_file",
                "Unable to import this report. Please check the file and try again.",
            )

        else:
            messages.success(
                request,
                f"Report stored successfully. "
                f"Report type: {batch.get_report_type_display()}. "
                f"Generation time: "
                f"{timezone.localtime(batch.report_generated_at, REPORT_TIMEZONE):%d %b %Y %H:%M:%S} IST. "
                f"{batch.sheet_count} sheet(s), "
                f"{batch.total_rows} raw rows preserved.",
            )

            classification = batch.file_metadata.get("report_classification", {})

            if classification.get("header_only"):
                messages.warning(
                    request,
                    "Order report headers detected, but no order data "
                    "rows were found. The original report has been archived.",
                )

            elif (
                classification.get("requested_type") == "auto"
                and classification.get("status") == "unrecognized"
            ):
                messages.info(
                    request,
                    "No supported order headers detected. Report archived under Other.",
                )

            if (
                batch.report_type == "orders"
                and not classification.get("header_only")
                and batch.marketplace_account.marketplace in PROCESSORS
            ):
                process_stored_report(batch)

            return redirect("octo_reports")

    latest_run = MarketplaceProcessingRun.objects.filter(
        import_batch_id=OuterRef("pk")
    ).order_by("-created_at", "-pk")

    reports = (
        MarketplaceImportBatch.objects.filter(
            marketplace_account__in=accounts,
            report_type="orders",
        )
        .select_related(
            "marketplace_account",
            "marketplace_account__seller",
            "uploaded_by",
        )
        .annotate(
            processing_status=Subquery(latest_run.values("status")[:1]),
            processing_error=Subquery(latest_run.values("error_details")[:1]),
        )
        .order_by("-created_at", "-id")
    )

    from django.db.models import Q

    class ReportHistoryFilterForm(forms.Form):
        q = forms.CharField(
            required=False,
            max_length=200,
            label="Search Reports",
            widget=forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Filename, seller or account ID",
                }
            ),
        )

        marketplace = forms.ChoiceField(
            required=False,
            choices=[],
            widget=forms.Select(
                attrs={
                    "class": "form-select",
                }
            ),
        )

        seller = forms.ModelChoiceField(
            required=False,
            queryset=Profile.objects.none(),
            empty_label="All Sellers",
            widget=forms.Select(
                attrs={
                    "class": "form-select",
                }
            ),
        )

        account = forms.ModelChoiceField(
            required=False,
            queryset=MarketplaceAccount.objects.none(),
            empty_label="All Accounts",
            label="Marketplace Account",
            widget=forms.Select(
                attrs={
                    "class": "form-select",
                }
            ),
        )

        report_type = forms.ChoiceField(
            required=False,
            choices=[
                ("", "All Order Reports"),
                ("orders", "Order Report"),
            ],
            widget=forms.Select(
                attrs={
                    "class": "form-select",
                }
            ),
        )

        uploaded_from = forms.DateField(
            required=False,
            widget=forms.DateInput(
                attrs={
                    "class": "form-control",
                    "type": "date",
                }
            ),
        )

        uploaded_to = forms.DateField(
            required=False,
            widget=forms.DateInput(
                attrs={
                    "class": "form-control",
                    "type": "date",
                }
            ),
        )

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)

            marketplace_field = MarketplaceAccount._meta.get_field("marketplace")

            self.fields["marketplace"].choices = [
                ("", "All Marketplaces"),
                *marketplace_field.choices,
            ]

            self.fields["account"].queryset = accounts

            self.fields["account"].label_from_instance = lambda obj: (
                f"{obj.get_marketplace_display()} | "
                f"{obj.account_name} | "
                f"{obj.seller_account_id}"
            )

            if is_admin:
                self.fields["seller"].queryset = (
                    Profile.objects.filter(pk__in=accounts.values("seller_id"))
                    .select_related("user")
                    .order_by("company", "id")
                )

                self.fields["seller"].label_from_instance = lambda obj: (
                    obj.company or obj.user.username
                )
            else:
                self.fields.pop("seller")

        def clean(self):
            cleaned = super().clean()

            start = cleaned.get("uploaded_from")
            end = cleaned.get("uploaded_to")

            if start and end and start > end:
                self.add_error(
                    "uploaded_to",
                    "End date cannot be before start date.",
                )

            return cleaned

    total_report_count = reports.count()

    filter_form = ReportHistoryFilterForm(request.GET)

    if filter_form.is_valid():
        filters = filter_form.cleaned_data

        search = filters.get("q")

        if search:
            reports = reports.filter(
                Q(file_name__icontains=search)
                | Q(marketplace_account__account_name__icontains=search)
                | Q(marketplace_account__seller_account_id__icontains=search)
                | Q(marketplace_account__seller__company__icontains=search)
                | Q(marketplace_account__seller__user__username__icontains=search)
            )

        if filters.get("marketplace"):
            reports = reports.filter(
                marketplace_account__marketplace=filters["marketplace"]
            )

        if is_admin and filters.get("seller"):
            reports = reports.filter(marketplace_account__seller=filters["seller"])

        if filters.get("account"):
            reports = reports.filter(marketplace_account=filters["account"])

        if filters.get("report_type"):
            reports = reports.filter(report_type=filters["report_type"])

        if filters.get("uploaded_from"):
            reports = reports.filter(created_at__date__gte=filters["uploaded_from"])

        if filters.get("uploaded_to"):
            reports = reports.filter(created_at__date__lte=filters["uploaded_to"])

    else:
        reports = reports.none()

    filter_params = request.GET.copy()
    filter_params.pop("page", None)
    filter_query = filter_params.urlencode()

    report_count = reports.count()

    page_obj = Paginator(reports, 25).get_page(request.GET.get("page"))

    return render(
        request,
        "octo/reports.html",
        {
            "is_octo_admin": is_admin,
            "can_process_reports": (
                request.user.is_authenticated and request.user.is_active
            ),
            "supported_order_processors": tuple(PROCESSORS),
            "form": form,
            "reports": page_obj,
            "page_obj": page_obj,
            "report_count": report_count,
            "total_report_count": total_report_count,
            "filter_form": filter_form,
            "filter_query": filter_query,
            "has_active_accounts": accounts.filter(is_active=True).exists(),
        },
    )


@login_required
def octo_report_download(request, batch_id):
    from django.http import Http404, HttpResponseNotAllowed

    from main.models import MarketplaceImportBatch

    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD"])

    _, accounts = octo_report_account_scope(request.user)

    batch = get_object_or_404(
        MarketplaceImportBatch.objects.filter(
            marketplace_account__in=accounts,
            status="completed",
        ),
        pk=batch_id,
    )

    if not batch.original_file:
        raise Http404("Original report unavailable.")

    try:
        report = batch.original_file.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404("Original report unavailable.")

    response = FileResponse(
        report,
        as_attachment=True,
        filename=batch.file_name,
        content_type="application/octet-stream",
    )

    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"

    return response


@login_required
def octo_report_detail(request, batch_id):
    import json

    from django.core.paginator import Paginator
    from django.db.models import TextField
    from django.db.models.functions import Cast
    from django.http import HttpResponseNotAllowed

    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD"])

    is_admin, accounts = octo_report_account_scope(request.user)

    batch = get_object_or_404(
        MarketplaceImportBatch.objects.select_related(
            "marketplace_account",
            "marketplace_account__seller",
            "uploaded_by",
        ),
        pk=batch_id,
        marketplace_account__in=accounts,
        status="completed",
    )

    sheet_counts = {
        item["sheet_index"]: item["row_count"]
        for item in batch.raw_rows.values("sheet_index").annotate(row_count=Count("id"))
    }

    sheets = []

    for sheet in batch.file_metadata.get("sheets", []):
        index = sheet["index"]

        sheets.append(
            {
                "index": index,
                "name": sheet["name"],
                "row_count": sheet_counts.get(index, 0),
            }
        )

    if not sheets:
        sheets = [
            {
                "index": item["sheet_index"],
                "name": item["sheet_name"],
                "row_count": item["row_count"],
            }
            for item in batch.raw_rows.values("sheet_index", "sheet_name")
            .annotate(row_count=Count("id"))
            .order_by("sheet_index")
        ]

    default_sheet = sheets[0]["index"] if sheets else 0

    try:
        selected_sheet = int(request.GET.get("sheet", default_sheet))
    except (ValueError, TypeError):
        selected_sheet = default_sheet

    valid_indexes = {sheet["index"] for sheet in sheets}

    if selected_sheet not in valid_indexes:
        selected_sheet = default_sheet

    search = request.GET.get("q", "").strip()[:200]

    queryset = batch.raw_rows.filter(sheet_index=selected_sheet).order_by("row_number")

    if search:
        queryset = queryset.annotate(
            searchable_data=Cast(
                "row_data",
                output_field=TextField(),
            )
        ).filter(searchable_data__icontains=search)

    paginator = Paginator(queryset, 50)
    page_obj = paginator.get_page(request.GET.get("page"))

    raw_rows = list(page_obj.object_list)

    column_count = max(
        (len(row.row_data) for row in raw_rows),
        default=0,
    )

    display_rows = []

    for row in raw_rows:
        cells = []

        for value in row.row_data:
            if value is None:
                cells.append("")
            elif isinstance(value, (dict, list)):
                cells.append(json.dumps(value, ensure_ascii=False))
            else:
                cells.append(str(value))

        cells.extend([""] * (column_count - len(cells)))

        display_rows.append(
            {
                "row_number": row.row_number,
                "cells": cells,
            }
        )

    return render(
        request,
        "octo/report_detail.html",
        {
            "batch": batch,
            "is_octo_admin": is_admin,
            "sheets": sheets,
            "selected_sheet": selected_sheet,
            "search": search,
            "page_obj": page_obj,
            "display_rows": display_rows,
            "columns": range(1, column_count + 1),
            "column_count": column_count,
        },
    )


@login_required
def octo_orders(request, reconciliation=False):

    if not reconciliation:
        from django.http import HttpResponseNotAllowed

        from main.services.octo_order_list import (
            get_order_list,
        )

        if request.method not in ("GET", "HEAD"):
            return HttpResponseNotAllowed(["GET", "HEAD"])

        is_admin, accounts = octo_report_account_scope(request.user)

        context = get_order_list(
            accounts,
            request.GET,
        )

        context["is_octo_admin"] = is_admin

        return render(
            request,
            "octo/order_list.html",
            context,
        )

    from collections import Counter
    from decimal import Decimal

    from django.http import HttpResponseNotAllowed

    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD"])
    from datetime import date

    from django.core.paginator import Paginator

    from main.services.octo_processors.meesho import (
        OrderRowValidationError,
        get_column_mapping,
        parse_order_row,
        recognize_order_report,
    )

    is_admin, accounts = octo_report_account_scope(request.user)

    account_id = request.GET.get("account", "").strip()
    status = request.GET.get("status", "").strip()
    search = request.GET.get("q", "").strip()[:200]
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()

    selected_accounts = accounts
    filter_error = ""

    if account_id:
        if (
            account_id.isascii()
            and account_id.isdigit()
            and len(account_id) <= 19
            and 0 < int(account_id) <= 9223372036854775807
        ):
            selected_accounts = accounts.filter(pk=int(account_id))
        else:
            selected_accounts = accounts.none()
            filter_error = "Invalid marketplace account."

    try:
        start = date.fromisoformat(date_from) if date_from else None
        end = date.fromisoformat(date_to) if date_to else None

        if start and end and start > end:
            raise ValueError

    except ValueError:
        start = end = None
        filter_error = "Please select a valid date range."

    status_choices = dict(MarketplaceOrder.Status.choices)

    if reconciliation:
        status_choices = {
            "customer_return": "Customer Return",
            "rto_complete": "RTO Complete",
            "rto_locked": "RTO Locked",
            "rto_ofd": "RTO OFD",
            "rto_delivery_failed": "RTO Delivery Failed",
            "cancelled": "Cancelled",
        }

    if status and status not in status_choices:
        filter_error = "Invalid order status."

    batches = (
        MarketplaceImportBatch.objects.filter(
            marketplace_account__in=selected_accounts,
            marketplace_account__marketplace="MEESHO",
            status="completed",
        )
        .select_related(
            "marketplace_account",
            "marketplace_account__seller",
        )
        .order_by("id")
    )

    grouped = {}
    invalid_rows = 0
    repeated_rows = 0
    conflicting_orders = set()
    recognized_reports = set()

    if not filter_error:
        for batch in batches:
            sheets = (
                batch.raw_rows.order_by("sheet_index")
                .values_list("sheet_index", flat=True)
                .distinct()
            )

            for sheet_index in sheets:
                rows = batch.raw_rows.filter(sheet_index=sheet_index).order_by(
                    "row_number"
                )

                header = rows.first()

                if not header:
                    continue

                if not recognize_order_report(header.row_data):
                    continue

                recognized_reports.add(batch.pk)
                mapping = get_column_mapping(header.row_data)

                for raw in rows.exclude(pk=header.pk).iterator():
                    try:
                        item = parse_order_row(raw.row_data, mapping)
                    except OrderRowValidationError:
                        invalid_rows += 1
                        continue

                    key = (
                        batch.marketplace_account_id,
                        item["marketplace_order_id"],
                    )

                    if key in grouped:
                        repeated_rows += 1

                        if grouped[key]["parsed"] != item:
                            conflicting_orders.add(key)

                        continue

                    grouped[key] = {
                        "parsed": item,
                        "account_name": batch.marketplace_account.account_name,
                        "seller": batch.marketplace_account.seller.company,
                        "marketplace": batch.marketplace_account.marketplace,
                        "batch_id": batch.pk,
                        "row_number": raw.row_number,
                    }

    warehouse_results = {}

    if reconciliation and not filter_error:
        from main.services.octo_return_reconciliation import (
            get_return_reconciliation,
        )

        warehouse_results = get_return_reconciliation(selected_accounts)

    orders = []

    for key, record in grouped.items():
        if key in conflicting_orders:
            continue

        item = dict(record["parsed"])

        if reconciliation:
            item["reported_status"] = item["status"]

            if item["credit_reason"].strip().upper() == "RTO_DELIVERY_FAILED":
                item["status"] = "rto_delivery_failed"

            warehouse_key = (
                key[0],
                item["marketplace_order_id"],
                item["seller_sku"],
            )

            warehouse = warehouse_results.get(warehouse_key)

            if (
                warehouse
                and item["status"] == "delivered"
                and "customer_return" in warehouse["shipment_types"]
            ):
                item["status"] = "customer_return"

            if item["status"] not in status_choices:
                continue

            if warehouse is None:
                warehouse = {
                    "awbs": [],
                    "awb_display": "",
                    "receipt_ids": [],
                    "shipment_types": [],
                    "expected": None,
                    "received": None,
                    "good": None,
                    "bad": None,
                    "wrong": None,
                    "missing": None,
                    "excess": None,
                    "pending_qc": None,
                    "awaiting_receipt": None,
                    "inspected": 0,
                    "review_required": False,
                    "internal_sku_mapped": None,
                    "status": (
                        "Return Not Confirmed"
                        if item["status"] == "cancelled"
                        else "AWB Mapping Pending"
                    ),
                }

            else:
                warehouse = dict(warehouse)

                if warehouse["expected"] > item["quantity"]:
                    warehouse["review_required"] = True
                    warehouse["status"] = "Review Required"

                elif (
                    warehouse["expected"] < item["quantity"]
                    and item["status"].startswith("rto_")
                    and not warehouse["review_required"]
                ):
                    warehouse["status"] = "Partial AWB Mapping"

            item["warehouse"] = warehouse
            item["marketplace_account_id"] = key[0]

        if start and item["order_date"] < start:
            continue

        if end and item["order_date"] > end:
            continue

        if status and item["status"] != status:
            continue

        if search:
            searchable = " ".join(
                [
                    item["marketplace_order_id"],
                    item["seller_sku"],
                    item["product_name"],
                    (
                        item["warehouse"]["awb_display"]
                        if reconciliation
                        else item["packet_id"]
                    ),
                ]
            ).casefold()

            if search.casefold() not in searchable:
                continue

        item.update(
            {
                "account_name": record["account_name"],
                "seller": record["seller"],
                "marketplace": record["marketplace"],
                "batch_id": record["batch_id"],
                "row_number": record["row_number"],
                "status_label": status_choices.get(item["status"], item["status"]),
            }
        )

        orders.append(item)

    orders.sort(
        key=lambda item: (
            item["order_date"],
            item["marketplace_order_id"],
        ),
        reverse=True,
    )

    counts = Counter(item["status"] for item in orders)

    warehouse_totals = {}

    if reconciliation:
        warehouse_fields = (
            "expected",
            "received",
            "good",
            "bad",
            "wrong",
            "missing",
            "excess",
            "pending_qc",
            "awaiting_receipt",
            "inspected",
        )

        for field in warehouse_fields:
            values = [
                item["warehouse"][field]
                for item in orders
                if item["warehouse"][field] is not None
            ]

            warehouse_totals[field] = sum(values) if values else None

        warehouse_totals["mapped_orders"] = sum(
            bool(item["warehouse"]["awbs"]) for item in orders
        )

        warehouse_totals["review_orders"] = sum(
            item["warehouse"]["review_required"] for item in orders
        )

        warehouse_totals["verified_customer_returns"] = sum(
            "customer_return" in item["warehouse"]["shipment_types"] for item in orders
        )

        warehouse_totals["verified_cancellation_returns"] = sum(
            "cancelled_return" in item["warehouse"]["shipment_types"] for item in orders
        )

        warehouse_totals["mapping_pending_orders"] = sum(
            item["warehouse"]["status"]
            in (
                "AWB Mapping Pending",
                "Partial AWB Mapping",
            )
            for item in orders
        )

        warehouse_totals["unconfirmed_cancellations"] = sum(
            item["status"] == "cancelled"
            and "cancelled_return" not in item["warehouse"]["shipment_types"]
            for item in orders
        )

    page_obj = Paginator(orders, 50).get_page(request.GET.get("page"))

    params = request.GET.copy()
    params.pop("page", None)

    context = {
        "is_octo_admin": is_admin,
        "warehouse_totals": warehouse_totals,
        "accounts": accounts,
        "selected_account": account_id,
        "selected_status": status,
        "status_choices": list(status_choices.items()),
        "search": search,
        "date_from": date_from,
        "date_to": date_to,
        "filter_error": filter_error,
        "page_obj": page_obj,
        "filter_query": params.urlencode(),
        "total_orders": len(orders),
        "total_units": sum(item["quantity"] for item in orders),
        "delivered": counts["delivered"],
        "customer_return": counts["customer_return"],
        "rto_delivery_failed": counts["rto_delivery_failed"],
        "total_rto": sum(
            counts[key]
            for key in (
                "rto_complete",
                "rto_locked",
                "rto_ofd",
                "rto_delivery_failed",
            )
        ),
        "total_reported_value": sum(
            (
                item["supplier_discounted_price"]
                for item in orders
                if item["supplier_discounted_price"] is not None
            ),
            Decimal("0.00"),
        ),
        "missing_prices": sum(
            item["supplier_discounted_price"] is None for item in orders
        ),
        "cancelled": counts["cancelled"],
        "rto_complete": counts["rto_complete"],
        "rto_locked": counts["rto_locked"],
        "rto_ofd": counts["rto_ofd"],
        "shipped": counts["shipped"],
        "lost": counts["lost"],
        "unknown": counts["unknown"],
        "recognized_reports": len(recognized_reports),
        "invalid_rows": invalid_rows,
        "repeated_rows": repeated_rows,
        "conflicting_orders": len(conflicting_orders),
    }

    return render(
        request,
        "octo/returns.html" if reconciliation else "octo/orders.html",
        context,
    )


@login_required
def octo_return_reconciliation(request):
    from django.contrib.auth.views import redirect_to_login
    from django.http import HttpResponseNotAllowed

    from main.models import MarketplaceOrderObservation
    from main.services.octo_combined_returns import (
        get_combined_returns,
    )

    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())

    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD"])

    is_admin, accounts = octo_report_account_scope(request.user)

    context = get_combined_returns(accounts, request.GET)
    context["is_octo_admin"] = is_admin

    context["return_kpis"] = [
        ("Orders", context["total_orders"], "primary"),
        ("Order Lines", context["total_items"], "info"),
        ("Reported Units", context["total_units"], "purple"),
        ("Reported RTO", context["reported_rto"], "warning"),
        ("Customer Returns", context["reported_customer_returns"], "danger"),
        ("Cancelled", context["reported_cancellations"], "warning"),
    ]

    warehouse = context["warehouse_totals"]

    context["warehouse_kpis"] = [
        ("Expected", warehouse["expected"], "primary"),
        ("Received", warehouse["received"], "info"),
        ("Good", warehouse["good"], "success"),
        ("Bad", warehouse["bad"], "danger"),
        ("Wrong", warehouse["wrong"], "danger"),
        ("Missing", warehouse["missing"], "danger"),
        ("Excess", warehouse["excess"], "warning"),
        ("Pending QC", warehouse["pending_qc"], "warning"),
        ("Awaiting Receipt", warehouse["awaiting_receipt"], "info"),
        ("Inspected Expected", warehouse["inspected"], "primary"),
        ("AWB Mapping Pending", warehouse["mapping_pending_items"], "warning"),
        ("Review Required", warehouse["review_items"], "danger"),
    ]

    context["has_flipkart"] = any(
        row["marketplace"] == "FLIPKART" for row in context["marketplace_summary"]
    )

    # Add source references only for the current page.
    page_rows = list(context["page_obj"])

    by_item = {row["item_id"]: row for row in page_rows}

    for row in page_rows:
        row["source_reports"] = []

    observations = (
        MarketplaceOrderObservation.objects.filter(
            order_item_id__in=by_item,
            raw_row__import_batch__marketplace_account__in=accounts,
        )
        .values(
            "order_item_id",
            "raw_row__import_batch_id",
            "raw_row__import_batch__marketplace_account_id",
            "raw_row__row_number",
        )
        .order_by(
            "raw_row__import_batch_id",
            "raw_row__row_number",
        )
    )

    for observation in observations:
        row = by_item[observation["order_item_id"]]

        if (
            observation["raw_row__import_batch__marketplace_account_id"]
            != row["marketplace_account_id"]
        ):
            continue

        row["source_reports"].append(
            {
                "batch_id": observation["raw_row__import_batch_id"],
                "row_number": observation["raw_row__row_number"],
            }
        )

    return render(
        request,
        "octo/combined_returns.html",
        context,
    )


@login_required
def octo_report_delete(request, batch_id):
    import logging

    from django.core.exceptions import PermissionDenied
    from django.db import transaction
    from django.db.models.deletion import ProtectedError
    from django.http import HttpResponseNotAllowed

    logger = logging.getLogger(__name__)

    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    is_admin, accounts = octo_report_account_scope(request.user)

    if not is_admin:
        raise PermissionDenied("Only administrators can delete reports.")

    try:
        with transaction.atomic():
            report = get_object_or_404(
                MarketplaceImportBatch.objects.select_for_update(),
                pk=batch_id,
                marketplace_account__in=accounts,
            )

            if report.report_type == "orders":
                messages.error(
                    request,
                    "Order Reports are preserved for version control "
                    "and audit history and cannot be deleted.",
                )
                return redirect("octo_reports")

            if report.status in ("pending", "processing"):
                messages.error(
                    request, "Reports currently being processed cannot be deleted."
                )
                return redirect("octo_reports")

            if report.processing_runs.exists():
                messages.error(
                    request, "This report has processing history and cannot be deleted."
                )
                return redirect("octo_reports")

            if report.raw_rows.filter(order_observations__isnull=False).exists():
                messages.error(request, "This report is linked to processed orders.")
                return redirect("octo_reports")

            file_name = report.file_name
            archive_name = report.original_file.name
            storage = report.original_file.storage
            raw_count = report.raw_rows.count()

            report.raw_rows.all().delete()
            report.delete()

            def remove_archive():
                if not archive_name:
                    return

                try:
                    storage.delete(archive_name)
                except Exception:
                    logger.exception(
                        "OCTO report archive cleanup failed: %s",
                        archive_name,
                    )
                    messages.warning(
                        request,
                        "Report data was deleted, but archive cleanup failed. "
                        "Please contact the administrator.",
                    )

            transaction.on_commit(remove_archive)

        messages.success(
            request, f"Report deleted: {file_name}. {raw_count} raw rows removed."
        )

    except ProtectedError:
        messages.error(
            request, "This report is linked to existing records and cannot be deleted."
        )

    return redirect("octo_reports")


# ============================================================
# OCTO - WAREHOUSE RETURN RECEIVING
# ============================================================


@login_required
def octo_warehouse_receiving(request):

    from django.contrib import messages
    from django.core.exceptions import (
        PermissionDenied,
        ValidationError,
    )
    from django.db import IntegrityError, OperationalError
    from django.http import HttpResponseNotAllowed
    from django.shortcuts import redirect, render
    from django.utils import timezone

    from main.models import (
        MarketplaceAccount,
        MarketplaceWarehouseReceipt,
    )
    from main.services.octo_warehouse_receiving import (
        WarehouseReceivingError,
    )

    if not request.user.is_active or not request.user.is_superuser:
        raise PermissionDenied("Warehouse receiving permission required.")

    if request.method not in ("GET", "HEAD", "POST"):
        return HttpResponseNotAllowed(["GET", "HEAD", "POST"])

    accounts = (
        MarketplaceAccount.objects.filter(is_active=True)
        .select_related("seller")
        .order_by("marketplace", "account_name", "id")
    )

    if request.GET.get("preview"):
        return octo_warehouse_receipt_detail(request, receipt_id=None)

    selected_account = request.GET.get("account", "")

    if request.method == "POST":
        selected_account = request.POST.get("account", "")
        awb_number = request.POST.get("awb_number", "").strip()
        courier_name = request.POST.get("courier_name", "").strip()

        try:
            from main.services.octo_reference_search import (
                search_return_reference,
            )

            search_reference = awb_number

            if not search_reference or len(search_reference) > 200:
                raise WarehouseReceivingError("Enter a valid AWB or order number.")

            account_id = None

            if selected_account:
                if (
                    not selected_account.isascii()
                    or not selected_account.isdigit()
                    or len(selected_account) > 19
                    or not 0 < int(selected_account) <= 9223372036854775807
                ):
                    raise WarehouseReceivingError("Invalid marketplace account.")

                account_id = int(selected_account)

                if not accounts.filter(pk=account_id).exists():
                    raise WarehouseReceivingError("Marketplace account is unavailable.")

            matches = search_return_reference(
                search_reference,
                user=request.user,
                account_id=account_id,
            )

            if not matches["account_ids"]:
                raise WarehouseReceivingError(
                    "No matching AWB or order found in imported "
                    "marketplace reports or saved shipments."
                )

            physical_awb = request.POST.get("physical_awb", "").strip()

            tracking_match = any(
                set(item["match_types"]) & {"tracking", "forward_awb", "reverse_awb"}
                for item in matches["items"]
            ) or bool(matches["shipments"])

            # Legacy unmatched receipts alone are not
            # sufficient evidence of a valid tracking number.

            if len(matches["account_ids"]) > 1 or (
                not tracking_match and not physical_awb
            ):
                return render(
                    request,
                    "octo/warehouse_reference_results.html",
                    {
                        "matches": matches,
                        "reference": search_reference,
                        "courier_name": courier_name,
                        "matching_accounts": accounts.filter(
                            pk__in=matches["account_ids"]
                        ),
                        "physical_awb": physical_awb,
                        "tracking_match": tracking_match,
                    },
                )

            account = accounts.get(pk=matches["account_ids"][0])

            selected_account = str(account.pk)

            if physical_awb:
                awb_number = physical_awb

            elif not tracking_match:
                raise WarehouseReceivingError("Enter the actual parcel AWB.")

            from urllib.parse import urlencode

            from django.core import signing
            from django.urls import reverse

            if not awb_number or len(awb_number) > 200:
                raise WarehouseReceivingError("Enter a valid AWB number.")

            if len(courier_name) > 150:
                raise WarehouseReceivingError("Invalid courier name.")

            existing = list(
                MarketplaceWarehouseReceipt.objects.filter(
                    marketplace_account=account,
                    awb_number__iexact=awb_number,
                )[:2]
            )

            if len(existing) > 1:
                raise WarehouseReceivingError(
                    "Multiple receipts found. Review required."
                )

            if existing:
                saved = existing[0]

                if saved.status == "void":
                    raise WarehouseReceivingError("Receipt is voided. Review required.")

                if (
                    courier_name
                    and saved.courier_name
                    and courier_name.casefold() != saved.courier_name.casefold()
                ):
                    raise WarehouseReceivingError(
                        "Courier differs from existing receipt."
                    )

                messages.info(request, "Existing receipt found.")

                return redirect(
                    "octo_warehouse_receipt_detail",
                    receipt_id=saved.pk,
                )

            token = signing.dumps(
                {
                    "account_id": account.pk,
                    "awb": awb_number,
                    "search_reference": search_reference,
                    "courier": courier_name,
                    "user_id": request.user.pk,
                },
                salt="octo_combined_receiving_v1",
            )

            return redirect(
                reverse("octo_warehouse_receiving")
                + "?"
                + urlencode({"preview": token})
            )

        except (
            WarehouseReceivingError,
            ValidationError,
        ) as exc:
            messages.error(request, str(exc))

        except MarketplaceAccount.DoesNotExist:
            messages.error(request, "Marketplace account is unavailable.")

        except (IntegrityError, OperationalError):
            messages.error(request, "Receipt could not be saved. Please scan again.")

        from urllib.parse import urlencode

        from django.urls import reverse

        return redirect(
            reverse("octo_warehouse_receiving")
            + "?"
            + urlencode({"account": selected_account})
        )

    from main.services.octo_actual_returns import get_actual_returns

    dashboard_accounts = accounts

    receipts = MarketplaceWarehouseReceipt.objects.filter(
        marketplace_account__in=accounts
    ).select_related(
        "marketplace_account",
        "shipment",
        "received_by",
    )

    if selected_account:
        if (
            selected_account.isascii()
            and selected_account.isdigit()
            and len(selected_account) <= 19
            and 0 < int(selected_account) <= 9223372036854775807
            and accounts.filter(pk=int(selected_account)).exists()
        ):
            dashboard_accounts = accounts.filter(pk=int(selected_account))

            receipts = receipts.filter(marketplace_account_id=int(selected_account))
        else:
            selected_account = ""

    saved_receipts = receipts.exclude(status="void")

    active_receipts = saved_receipts.filter(
        shipment__isnull=False,
        shipment__is_verified=True,
        shipment__shipment_type__in=[
            "customer_return",
            "rto",
            "cancelled_return",
        ],
    ).exclude(status="unmatched")

    actual = get_actual_returns(dashboard_accounts)

    warehouse_marketplace_summary = []

    marketplaces = (
        dashboard_accounts.order_by("marketplace")
        .values_list("marketplace", flat=True)
        .distinct()
    )

    for marketplace in marketplaces:
        data = actual["by_marketplace"].get(marketplace, {})

        market_receipts = saved_receipts.filter(
            marketplace_account__marketplace=marketplace
        )

        totals = data.get("total", {})

        warehouse_marketplace_summary.append(
            {
                "marketplace": marketplace,
                "saved_parcels": market_receipts.count(),
                "completed_parcels": totals.get("parcels", 0),
                "unmatched": market_receipts.filter(status="unmatched").count(),
                "pending_qc": market_receipts.filter(status="pending_qc").count(),
                "disputed": market_receipts.filter(status="disputed").count(),
                "customer_return": data.get("customer_return", {}).get("confirmed", 0),
                "rto": data.get("rto", {}).get("confirmed", 0),
                "cancelled_return": data.get("cancelled_return", {}).get(
                    "confirmed", 0
                ),
                "received": totals.get("received", 0),
                "confirmed": totals.get("confirmed", 0),
                "good": totals.get("good", 0),
                "bad": totals.get("bad", 0),
                "wrong": totals.get("wrong", 0),
                "missing": totals.get("missing", 0),
                "excess": totals.get("excess", 0),
            }
        )

    context = {
        "accounts": accounts,
        "selected_account": selected_account,
        "total_received": saved_receipts.count(),
        "received_today": saved_receipts.filter(
            received_at__date=timezone.localdate()
        ).count(),
        "unmatched_count": saved_receipts.filter(status="unmatched").count(),
        "pending_qc_count": saved_receipts.filter(status="pending_qc").count(),
        "completed_count": actual["total"]["parcels"],
        "disputed_count": saved_receipts.filter(status="disputed").count(),
        "actual_returns": actual,
        "warehouse_marketplace_summary": warehouse_marketplace_summary,
        "receipts": saved_receipts.order_by("-received_at", "-id")[:50],
    }

    return render(
        request,
        "octo/warehouse_receiving.html",
        context,
    )


# ============================================================
# OCTO - WAREHOUSE RECEIPT DETAIL AND ORDER MAPPING
# ============================================================


@login_required
def octo_warehouse_receipt_detail(request, receipt_id):

    from django.contrib import messages
    from django.core.exceptions import PermissionDenied, ValidationError
    from django.db import IntegrityError, OperationalError
    from django.db.models import Q
    from django.http import HttpResponseNotAllowed
    from django.shortcuts import get_object_or_404, redirect, render

    from main.models import (
        MarketplaceAccount,
        MarketplaceOrderItem,
        MarketplaceShipmentItem,
        MarketplaceWarehouseReceipt,
    )
    from main.services.octo_warehouse_mapping import (
        ALLOWED_RETURN_STATUSES,
        map_return_receipt,
    )
    from main.services.octo_warehouse_qc import (
        complete_return_qc,
    )
    from main.services.octo_warehouse_receiving import (
        WarehouseReceivingError,
    )

    if not request.user.is_active or not request.user.is_superuser:
        raise PermissionDenied("Warehouse mapping permission required.")

    if request.method not in ("GET", "HEAD", "POST"):
        return HttpResponseNotAllowed(["GET", "HEAD", "POST"])

    from urllib.parse import urlencode

    from django.core import signing
    from django.db import transaction
    from django.urls import reverse
    from django.utils import timezone

    is_preview = receipt_id is None
    preview_token = ""
    search_reference = ""

    if is_preview:
        preview_token = request.GET.get("preview", "")

        try:
            payload = signing.loads(
                preview_token,
                salt="octo_combined_receiving_v1",
                max_age=3600,
            )

            if payload["user_id"] != request.user.pk:
                raise signing.BadSignature("Preview user mismatch.")

        except (
            signing.BadSignature,
            KeyError,
            TypeError,
        ):
            messages.error(request, "Preview expired or invalid. Scan again.")

            return redirect("octo_warehouse_receiving")

        account = get_object_or_404(
            MarketplaceAccount,
            pk=payload["account_id"],
            is_active=True,
        )

        existing = list(
            MarketplaceWarehouseReceipt.objects.filter(
                marketplace_account=account,
                awb_number__iexact=payload["awb"],
            )[:2]
        )

        if len(existing) > 1:
            messages.error(request, "Multiple receipts found. Review required.")
            return redirect("octo_warehouse_receiving")

        if existing:
            if existing[0].status == "void":
                messages.error(request, "Receipt is voided. Review required.")
                return redirect("octo_warehouse_receiving")

            return redirect(
                "octo_warehouse_receipt_detail",
                receipt_id=existing[0].pk,
            )

        search_reference = payload.get("search_reference", payload["awb"])

        receipt = MarketplaceWarehouseReceipt(
            marketplace_account=account,
            awb_number=payload["awb"],
            courier_name=payload["courier"],
            status="unmatched",
        )

        receipt_form_url = (
            reverse("octo_warehouse_receiving")
            + "?"
            + urlencode({"preview": preview_token})
        )

    else:
        receipt = get_object_or_404(
            MarketplaceWarehouseReceipt.objects.select_related(
                "marketplace_account",
                "shipment",
                "received_by",
            ),
            pk=receipt_id,
        )

        receipt_form_url = reverse(
            "octo_warehouse_receipt_detail",
            kwargs={"receipt_id": receipt.pk},
        )

    if request.method == "POST":
        if request.POST.get("action") == "complete_qc":
            if is_preview:
                messages.error(request, "Complete the combined receiving form.")
                return redirect(receipt_form_url)

            try:
                if receipt.status != "pending_qc":
                    raise WarehouseReceivingError("Receipt is not available for QC.")

                if not receipt.shipment_id:
                    raise WarehouseReceivingError("Complete AWB mapping first.")

                if request.POST.get("confirm_qc") != "yes":
                    raise WarehouseReceivingError(
                        "Confirm physical product verification."
                    )

                shipment_items = list(receipt.shipment.items.all())

                if not shipment_items:
                    raise WarehouseReceivingError("No mapped shipment products found.")

                item_results = {}

                for shipment_item in shipment_items:
                    quantities = {}

                    for field in (
                        "good_quantity",
                        "damaged_quantity",
                        "wrong_product_quantity",
                    ):
                        raw_value = request.POST.get(
                            f"{field}_{shipment_item.pk}",
                            "",
                        )

                        if (
                            not raw_value.isascii()
                            or not raw_value.isdigit()
                            or len(raw_value) > 10
                            or int(raw_value) > 2147483647
                        ):
                            raise WarehouseReceivingError(
                                "Enter valid non-negative QC quantities."
                            )

                        quantities[field] = int(raw_value)

                    received = sum(quantities.values())

                    if received > 2147483647:
                        raise WarehouseReceivingError(
                            "Received quantity exceeds allowed limit."
                        )

                    item_results[shipment_item.pk] = {
                        **quantities,
                        "received_quantity": received,
                        "remarks": request.POST.get(
                            f"remarks_{shipment_item.pk}",
                            "",
                        ),
                    }

                result = complete_return_qc(
                    receipt_id=receipt.pk,
                    item_results=item_results,
                    qc_by=request.user,
                    remarks=request.POST.get("qc_remarks", ""),
                )

                summary = (
                    f"QC completed. "
                    f"Received: {result['received_quantity']}, "
                    f"Good: {result['good_quantity']}, "
                    f"Bad: {result['damaged_quantity']}, "
                    f"Wrong: {result['wrong_product_quantity']}, "
                    f"Missing: {result['missing_quantity']}, "
                    f"Excess: {result['excess_quantity']}."
                )

                if result["has_discrepancy"]:
                    messages.warning(request, summary + " Discrepancy review required.")
                else:
                    messages.success(request, summary)

            except (
                WarehouseReceivingError,
                ValidationError,
            ) as exc:
                messages.error(request, str(exc))

            except (
                MarketplaceAccount.DoesNotExist,
                MarketplaceWarehouseReceipt.DoesNotExist,
            ):
                messages.error(request, "Receipt or account is unavailable.")

            except (IntegrityError, OperationalError):
                messages.error(request, "QC could not be saved. Please try again.")

            return redirect(
                "octo_warehouse_receipt_detail",
                receipt_id=receipt.pk,
            )

        try:
            if receipt.status != "unmatched":
                raise WarehouseReceivingError("Receipt is not available for mapping.")

            if request.POST.get("confirm_verification") != "yes":
                raise WarehouseReceivingError(
                    "Confirm AWB and physical parcel verification."
                )

            selected_ids = request.POST.getlist("item_ids")

            if not selected_ids or len(selected_ids) > 100:
                raise WarehouseReceivingError("Select between 1 and 100 order items.")

            item_quantities = {}

            for raw_id in selected_ids:
                if (
                    not raw_id.isascii()
                    or not raw_id.isdigit()
                    or len(raw_id) > 19
                    or not 0 < int(raw_id) <= 9223372036854775807
                ):
                    raise WarehouseReceivingError("Invalid order item.")

                item_id = int(raw_id)

                if item_id in item_quantities:
                    raise WarehouseReceivingError("Duplicate order item selection.")

                raw_qty = request.POST.get(f"quantity_{item_id}", "")

                if (
                    not raw_qty.isascii()
                    or not raw_qty.isdigit()
                    or len(raw_qty) > 10
                    or not 0 < int(raw_qty) <= 2147483647
                ):
                    raise WarehouseReceivingError("Enter a valid positive quantity.")

                item_quantities[item_id] = int(raw_qty)

            qc_by_order_item = {}

            for item_id in item_quantities:
                quantities = {}

                for field in (
                    "good_quantity",
                    "damaged_quantity",
                    "wrong_product_quantity",
                ):
                    value = request.POST.get(f"{field}_{item_id}", "")

                    if (
                        not value.isascii()
                        or not value.isdigit()
                        or len(value) > 10
                        or int(value) > 2147483647
                    ):
                        raise WarehouseReceivingError(
                            "Enter valid QC quantities for every selected product."
                        )

                    quantities[field] = int(value)

                received = sum(quantities.values())

                if received > 2147483647:
                    raise WarehouseReceivingError(
                        "Received quantity exceeds allowed limit."
                    )

                qc_by_order_item[item_id] = {
                    **quantities,
                    "received_quantity": received,
                    "remarks": request.POST.get(f"qc_remarks_{item_id}", ""),
                }

            # Receipt, mapping and QC must all succeed.

            with transaction.atomic():
                if is_preview:
                    account = MarketplaceAccount.objects.select_for_update().get(
                        pk=receipt.marketplace_account_id,
                        is_active=True,
                    )

                    if MarketplaceWarehouseReceipt.objects.filter(
                        marketplace_account=account,
                        awb_number__iexact=receipt.awb_number,
                    ).exists():
                        raise WarehouseReceivingError(
                            "Receipt already exists. Scan again."
                        )

                    receipt.received_by = request.user
                    receipt.received_at = timezone.now()

                    receipt.full_clean()
                    receipt.save(force_insert=True)

                mapping = map_return_receipt(
                    receipt_id=receipt.pk,
                    item_quantities=item_quantities,
                    shipment_type=request.POST.get("shipment_type", ""),
                    courier_name=request.POST.get("courier_name", ""),
                    verified_by=request.user,
                    verification_notes=request.POST.get("verification_notes", ""),
                )

                shipment_items = list(
                    MarketplaceShipmentItem.objects.filter(
                        shipment_id=mapping["shipment_id"]
                    )
                )

                qc_results = {
                    item.pk: qc_by_order_item[item.order_item_id]
                    for item in shipment_items
                }

                result = complete_return_qc(
                    receipt_id=receipt.pk,
                    item_results=qc_results,
                    qc_by=request.user,
                    remarks=request.POST.get("qc_remarks", ""),
                )

            summary = (
                f"Receipt saved and QC completed. "
                f"Received: {result['received_quantity']}, "
                f"Good: {result['good_quantity']}, "
                f"Bad: {result['damaged_quantity']}, "
                f"Wrong: {result['wrong_product_quantity']}, "
                f"Missing: {result['missing_quantity']}, "
                f"Excess: {result['excess_quantity']}."
            )

            if result["has_discrepancy"]:
                messages.warning(request, summary + " Review discrepancies.")
            else:
                messages.success(request, summary)

            return redirect(
                "octo_warehouse_receipt_detail",
                receipt_id=result["receipt_id"],
            )

        except (
            WarehouseReceivingError,
            ValidationError,
        ) as exc:
            messages.error(request, str(exc))

        except (
            MarketplaceAccount.DoesNotExist,
            MarketplaceWarehouseReceipt.DoesNotExist,
        ):
            messages.error(request, "Receipt or marketplace account is unavailable.")

        except (IntegrityError, OperationalError):
            messages.error(request, "Mapping could not be saved. Please try again.")

        return redirect(receipt_form_url)

    search = request.GET.get("q", "").strip()[:200]
    shipment_type = request.GET.get("shipment_type", "rto")

    if shipment_type not in ALLOWED_RETURN_STATUSES:
        shipment_type = "rto"

    candidates = []
    automatic_awb_match = False
    automatic_awb_notice = ""
    automatic_item_ids = []
    suggested_courier = receipt.courier_name
    awb_matches = []

    if (
        receipt.status == "unmatched"
        and not search
        and receipt.marketplace_account.is_active
    ):
        from main.services.octo_reference_search import (
            search_return_reference,
        )

        reference = search_reference or str(receipt.awb_number or "").strip()

        matched = search_return_reference(
            reference,
            user=request.user,
            account_id=receipt.marketplace_account_id,
        )

        matched_ids = {row["item_id"] for row in matched["items"]}

        matched_shipment_ids = [
            row["id"] for row in matched["shipments"] if row["is_verified"]
        ]

        matched_ids.update(
            MarketplaceShipmentItem.objects.filter(
                shipment_id__in=matched_shipment_ids,
                order_item__order__marketplace_account_id=(
                    receipt.marketplace_account_id
                ),
            ).values_list("order_item_id", flat=True)
        )

        awb_matches = list(
            MarketplaceOrderItem.objects.filter(
                pk__in=matched_ids,
                order__marketplace_account_id=(receipt.marketplace_account_id),
            )
            .select_related(
                "order",
                "internal_sku",
            )
            .order_by("id")[:101]
        )

        if len(awb_matches) > 100:
            automatic_awb_notice = "Too many AWB matches. Manual review required."

        elif awb_matches:
            possible_types = {
                return_type
                for item in awb_matches
                for return_type, statuses in ALLOWED_RETURN_STATUSES.items()
                if item.status in statuses
            }

            if len(possible_types) == 1:
                shipment_type = next(iter(possible_types))

                automatic_item_ids = [
                    item.pk
                    for item in awb_matches
                    if item.status in ALLOWED_RETURN_STATUSES[shipment_type]
                ]

                automatic_awb_match = bool(automatic_item_ids)

                if automatic_awb_match:
                    couriers = set()

                    for item in awb_matches:
                        raw = item.raw_data or {}
                        original = raw.get("original_fields") or {}

                        courier = (
                            original.get("transname")
                            or original.get("courier code")
                            or raw.get("courier_name")
                            or ""
                        )

                        courier = str(courier).strip()

                        if courier and len(courier) <= 150:
                            couriers.add(courier)

                    if not suggested_courier and len(couriers) == 1:
                        suggested_courier = next(iter(couriers))

            else:
                automatic_awb_notice = (
                    "AWB found, but the return type is ambiguous "
                    "or the order is not eligible. "
                    "Please verify and search manually."
                )

        else:
            automatic_awb_notice = (
                "No exact AWB match found in imported orders. "
                "Search using the marketplace order reference."
            )

    if receipt.status == "unmatched" and (search or automatic_awb_match):
        items = (
            MarketplaceOrderItem.objects.filter(
                order__marketplace_account_id=(receipt.marketplace_account_id),
                status__in=ALLOWED_RETURN_STATUSES[shipment_type],
            )
            .filter(
                Q(pk__in=automatic_item_ids)
                if automatic_awb_match
                else (
                    Q(order__marketplace_order_id__icontains=search)
                    | Q(marketplace_order_item_id__icontains=search)
                    | Q(marketplace_release_id__icontains=search)
                    | Q(seller_sku__icontains=search)
                    | Q(product_name__icontains=search)
                )
            )
            .select_related(
                "order",
                "internal_sku",
            )
            .order_by("-order__order_date", "-id")[:100]
        )

        allocations = {
            row["order_item_id"]: row["total"]
            for row in MarketplaceShipmentItem.objects.filter(
                order_item_id__in=[item.pk for item in items],
                shipment__shipment_type__in=[
                    "rto",
                    "customer_return",
                    "cancelled_return",
                ],
            )
            .values("order_item_id")
            .annotate(total=Sum("quantity"))
        }

        for item in items:
            available = item.quantity - allocations.get(item.pk, 0)

            if available > 0:
                candidates.append(
                    {
                        "item": item,
                        "available_quantity": available,
                    }
                )

    receipt_items = (
        []
        if is_preview
        else receipt.items.select_related(
            "shipment_item",
            "shipment_item__order_item",
            "shipment_item__order_item__order",
        )
    )

    qc_items = []

    if receipt.status == "pending_qc" and receipt.shipment_id:
        qc_items = receipt.shipment.items.select_related(
            "order_item",
            "order_item__order",
            "order_item__internal_sku",
        ).order_by("id")

    qc_totals = None

    if receipt.status == "completed":
        qc_totals = {
            "expected": 0,
            "received": 0,
            "good": 0,
            "bad": 0,
            "wrong": 0,
            "missing": 0,
            "excess": 0,
        }

        for line in receipt_items:
            qc_totals["expected"] += line.expected_quantity
            qc_totals["received"] += line.received_quantity
            qc_totals["good"] += line.good_quantity
            qc_totals["bad"] += line.damaged_quantity
            qc_totals["wrong"] += line.wrong_product_quantity
            qc_totals["missing"] += line.missing_quantity
            qc_totals["excess"] += line.excess_quantity

    context = {
        "receipt": receipt,
        "is_preview": is_preview,
        "preview_token": preview_token,
        "receipt_form_url": receipt_form_url,
        "receipt_items": receipt_items,
        "qc_items": qc_items,
        "qc_totals": qc_totals,
        "search": search,
        "shipment_type": shipment_type,
        "candidates": candidates,
        "automatic_awb_match": automatic_awb_match,
        "automatic_awb_notice": automatic_awb_notice,
        "automatic_single_match": (
            automatic_awb_match and len(awb_matches) == 1 and len(candidates) == 1
        ),
        "suggested_courier": suggested_courier,
        "return_types": [
            ("rto", "Return to Origin"),
            ("customer_return", "Customer Return"),
            ("cancelled_return", "Cancellation Return"),
        ],
    }

    return render(
        request,
        "octo/warehouse_receipt_detail.html",
        context,
    )


# ============================================================
# OCTO WAREHOUSE MANAGEMENT
# ============================================================


@login_required
def octo_warehouses(request):

    from django import forms
    from django.contrib import messages
    from django.core.exceptions import PermissionDenied
    from django.core.paginator import Paginator
    from django.db import IntegrityError, transaction
    from django.db.models import Q
    from django.http import HttpResponseNotAllowed
    from django.shortcuts import get_object_or_404, redirect, render

    from main.models import (
        MarketplaceAccount,
        OctoWarehouse,
    )

    if not (request.user.is_active and request.user.is_superuser):
        raise PermissionDenied

    if request.method not in ("GET", "HEAD", "POST"):
        return HttpResponseNotAllowed(["GET", "HEAD", "POST"])

    Profile = OctoWarehouse._meta.get_field("seller").related_model

    seller_ids = MarketplaceAccount.objects.filter(is_active=True).values_list(
        "seller_id",
        flat=True,
    )

    sellers = (
        Profile.objects.filter(Q(pk__in=seller_ids) | Q(octo_warehouses__isnull=False))
        .distinct()
        .order_by("pk")
    )

    class WarehouseForm(forms.ModelForm):
        class Meta:
            model = OctoWarehouse

            fields = [
                "seller",
                "code",
                "name",
                "address",
                "city",
                "state",
                "pin_code",
                "contact_person",
                "mobile_number",
                "is_active",
            ]

        def __init__(self, *args, **kwargs):

            super().__init__(*args, **kwargs)

            self.fields["seller"].queryset = sellers

            if self.instance.pk:
                self.fields["seller"].disabled = True
                self.fields["code"].disabled = True

            for field in self.fields.values():
                if isinstance(
                    field.widget,
                    forms.CheckboxInput,
                ):
                    field.widget.attrs["class"] = "form-check-input"

                elif isinstance(
                    field.widget,
                    forms.Select,
                ):
                    field.widget.attrs["class"] = "form-select"

                else:
                    field.widget.attrs["class"] = "form-control"

            self.fields["address"].widget.attrs["rows"] = 2

        def clean_code(self):

            return self.cleaned_data["code"].strip().upper()

    def valid_id(value):

        return (
            isinstance(value, str)
            and value.isascii()
            and value.isdigit()
            and len(value) <= 19
            and 0 < int(value) <= 9223372036854775807
        )

    editing = None
    form = WarehouseForm(initial={"is_active": True})

    if request.method == "POST":
        action = request.POST.get("action", "")

        if action not in (
            "create",
            "update",
            "activate",
            "deactivate",
        ):
            messages.error(
                request,
                "Invalid warehouse action.",
            )

            return redirect("octo_warehouses")

        warehouse_id = request.POST.get(
            "warehouse_id",
            "",
        )

        if action != "create":
            if not valid_id(warehouse_id):
                messages.error(
                    request,
                    "Invalid warehouse ID.",
                )

                return redirect("octo_warehouses")

        try:
            with transaction.atomic():
                if action != "create":
                    editing = get_object_or_404(
                        OctoWarehouse.objects.select_for_update(),
                        pk=int(warehouse_id),
                    )

                if action in (
                    "activate",
                    "deactivate",
                ):
                    editing.is_active = action == "activate"

                    editing.full_clean()

                    editing.save(
                        update_fields=[
                            "is_active",
                            "updated_at",
                        ]
                    )

                    messages.success(
                        request,
                        "Warehouse status updated.",
                    )

                    return redirect("octo_warehouses")

                form = WarehouseForm(
                    request.POST,
                    instance=editing,
                )

                if form.is_valid():
                    warehouse = form.save(commit=False)

                    warehouse.full_clean()
                    warehouse.save()

                    messages.success(
                        request,
                        (
                            "Warehouse updated successfully."
                            if editing
                            else "Warehouse created successfully."
                        ),
                    )

                    return redirect("octo_warehouses")

                messages.error(
                    request,
                    "Please correct the warehouse form errors.",
                )

        except IntegrityError:
            form.add_error(
                None,
                "Warehouse could not be saved. Check duplicate codes.",
            )

        except Exception as exc:
            from django.core.exceptions import ValidationError

            if isinstance(exc, ValidationError):
                form.add_error(
                    None,
                    " ".join(exc.messages),
                )

            else:
                raise

    elif request.GET.get("edit"):
        edit_id = request.GET.get("edit", "")

        if valid_id(edit_id):
            editing = get_object_or_404(
                OctoWarehouse,
                pk=int(edit_id),
            )

            form = WarehouseForm(
                instance=editing,
            )

    warehouses = OctoWarehouse.objects.select_related("seller").order_by(
        "seller_id",
        "name",
        "id",
    )

    search = request.GET.get("q", "").strip()[:200]

    selected_seller = request.GET.get("seller", "").strip()

    selected_status = request.GET.get("status", "").strip()

    filter_error = ""

    if selected_seller:
        if (
            valid_id(selected_seller)
            and sellers.filter(pk=int(selected_seller)).exists()
        ):
            warehouses = warehouses.filter(seller_id=int(selected_seller))

        else:
            warehouses = warehouses.none()
            filter_error = "Invalid seller filter."

    if selected_status == "active":
        warehouses = warehouses.filter(is_active=True)

    elif selected_status == "inactive":
        warehouses = warehouses.filter(is_active=False)

    elif selected_status:
        warehouses = warehouses.none()
        filter_error = "Invalid warehouse status."

    if search:
        warehouses = warehouses.filter(
            Q(code__icontains=search)
            | Q(name__icontains=search)
            | Q(city__icontains=search)
            | Q(state__icontains=search)
            | Q(pin_code__icontains=search)
            | Q(seller__company__icontains=search)
        )

    total_warehouses = warehouses.count()

    active_warehouses = warehouses.filter(is_active=True).count()

    inactive_warehouses = total_warehouses - active_warehouses

    page_obj = Paginator(
        warehouses,
        25,
    ).get_page(request.GET.get("page"))

    params = request.GET.copy()

    params.pop("page", None)
    params.pop("edit", None)

    return render(
        request,
        "octo/warehouses.html",
        {
            "form": form,
            "editing": editing,
            "sellers": sellers,
            "page_obj": page_obj,
            "total_warehouses": total_warehouses,
            "active_warehouses": active_warehouses,
            "inactive_warehouses": inactive_warehouses,
            "search": search,
            "selected_seller": selected_seller,
            "selected_status": selected_status,
            "filter_error": filter_error,
            "filter_query": params.urlencode(),
        },
    )


def octo_returns(request):

    from django.contrib.auth.views import redirect_to_login
    from django.http import HttpResponseNotAllowed

    from main.services.octo_actual_returns_report import (
        get_actual_returns_report,
    )

    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())

    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD"])

    is_admin, accounts = octo_report_account_scope(request.user)

    context = get_actual_returns_report(
        accounts,
        request.GET,
    )

    context["is_octo_admin"] = is_admin

    return render(
        request,
        "octo/actual_returns.html",
        context,
    )
