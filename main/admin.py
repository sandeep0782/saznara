from typing import ClassVar

from django.contrib import admin

from main.models import SKU, VMS, Brand, Gender, MarketplaceAccount, MarketplaceMapping

admin.site.register(Brand)
admin.site.register(Gender)
admin.site.register(VMS)
admin.site.register(MarketplaceAccount)


@admin.register(SKU)
class SKUAdmin(admin.ModelAdmin):
    search_fields: ClassVar[list[str]] = [
        "sku",
        "old_sku",
        "van",
        "ean",
        "style_id",
        "style_no",
        "ref_no",
        "vendor__company",
    ]


@admin.register(MarketplaceMapping)
class MarketplaceMappingAdmin(admin.ModelAdmin):
    search_fields: ClassVar[list[str]] = [
        "marketplace",
        "attribute",
        "source_value",
        "mapped_value",
    ]

    list_display: ClassVar[list[str]] = [
        "marketplace",
        "attribute",
        "source_value",
        "mapped_value",
        "is_active",
        "created_at",
    ]

    list_filter: ClassVar[list[str]] = [
        "marketplace",
        "attribute",
        "is_active",
    ]
