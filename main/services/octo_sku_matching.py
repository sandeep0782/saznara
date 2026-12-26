
"""
OCTO marketplace SKU matching service.

Matching includes seller-owned and explicitly authorized shared SKUs.
This service does not modify database records or inventory.
"""

from collections import defaultdict

from django.db.models import Q

from main.models import (
    MarketplaceAccount,
    MarketplaceSKUMapping,
    OctoSharedSKUAccess,
    SKU,
)


class MarketplaceSKUMatcher:

    LEGACY_FIELDS = (
        "old_sku",
        "van",
        "ean",
        "style_id",
        "ref_no",
    )

    def __init__(self, marketplace_account):

        if not isinstance(
            marketplace_account, MarketplaceAccount
        ) or not marketplace_account.pk:

            raise ValueError(
                "A saved marketplace account is required."
            )

        account = MarketplaceAccount.objects.get(
            pk=marketplace_account.pk
        )

        self.account_id = account.pk
        self.seller_id = account.seller_id

        self.sku_details = {}
        self.verified_mappings = {}
        self.blocked_mappings = set()

        self.lookup = {
            field: defaultdict(set)
            for field in ("sku", *self.LEGACY_FIELDS)
        }

        self._load_seller_skus()
        self._load_verified_mappings()

    def _load_seller_skus(self):

        records = SKU.objects.filter(
            Q(vendor_id=self.seller_id)
            | Q(
                pk__in=OctoSharedSKUAccess.objects.filter(
                    seller_id=self.seller_id,
                    is_active=True,
                    sku__vendor__isnull=False,
                ).values("sku_id")
            )
        ).values(
            "id",
            "sku",
            "old_sku",
            "van",
            "ean",
            "style_id",
            "ref_no",
            "purchase_price",
        )

        for record in records.iterator():

            sku_id = record["id"]

            self.sku_details[sku_id] = record

            for field in self.lookup:

                value = record[field]

                if value is None:
                    continue

                value = str(value).strip()

                if value:
                    self.lookup[field][value].add(sku_id)

    def _load_verified_mappings(self):

        mappings = MarketplaceSKUMapping.objects.filter(
            marketplace_account_id=self.account_id
        ).values(
            "marketplace_sku",
            "internal_sku_id",
            "is_active",
            "is_verified",
        )

        for mapping in mappings.iterator():

            code = mapping["marketplace_sku"]
            sku_id = mapping["internal_sku_id"]

            if (
                mapping["is_active"]
                and mapping["is_verified"]
                and sku_id in self.sku_details
            ):

                self.verified_mappings[code] = sku_id

            else:

                self.blocked_mappings.add(code)

    def _result(
        self,
        code,
        status,
        sku_id=None,
        candidates=None,
    ):

        record = self.sku_details.get(sku_id, {})

        return {
            "marketplace_sku": code,
            "match_status": status,
            "internal_sku_id": sku_id,
            "internal_sku": record.get("sku"),
            "master_purchase_price": record.get(
                "purchase_price"
            ),
            "historical_purchase_cost": None,
            "candidates": candidates or [],
        }

    def match(self, marketplace_sku):

        code = (
            ""
            if marketplace_sku is None
            else str(marketplace_sku).strip()
        )

        if not code:

            return self._result(
                code,
                "missing_sku",
            )

        if code in self.verified_mappings:

            return self._result(
                code,
                "verified_mapping",
                self.verified_mappings[code],
            )

        if code in self.blocked_mappings:

            return self._result(
                code,
                "mapping_review_required",
            )

        exact = self.lookup["sku"].get(
            code, set()
        )

        if len(exact) == 1:

            return self._result(
                code,
                "exact_match",
                next(iter(exact)),
            )

        if len(exact) > 1:

            return self._result(
                code,
                "ambiguous_match",
                candidates=[
                    {
                        "internal_sku_id": sku_id,
                        "internal_sku":
                            self.sku_details[sku_id]["sku"],
                        "matched_fields": ["sku"],
                    }
                    for sku_id in sorted(exact)
                ],
            )

        legacy = defaultdict(list)

        for field in self.LEGACY_FIELDS:

            for sku_id in self.lookup[field].get(
                code, set()
            ):

                legacy[sku_id].append(field)

        candidates = [
            {
                "internal_sku_id": sku_id,
                "internal_sku":
                    self.sku_details[sku_id]["sku"],
                "matched_fields": matched_fields,
            }
            for sku_id, matched_fields
            in sorted(legacy.items())
        ]

        if len(candidates) == 1:

            return self._result(
                code,
                "mapping_suggestion",
                candidates=candidates,
            )

        if len(candidates) > 1:

            return self._result(
                code,
                "ambiguous_match",
                candidates=candidates,
            )

        return self._result(
            code,
            "unmatched",
        )
