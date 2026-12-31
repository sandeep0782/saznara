from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from main.services.octo_report_timestamp import auto_report_version
from main.services.octo_report_version import (
    REPORT_TIMEZONE,
    ReportVersionError,
    validate_order_report_version,
)


class MeeshoSameDayUploadTests(SimpleTestCase):
    june = "Orders_2026-06-01_2026-06-30_2026-08-07_11_6-11_11_4451056.csv"
    july = "Orders_2026-07-01_2026-07-31_2026-08-07_11_12-11_17_4451056.csv"

    def validate(self, filename, previous=None, stored_version=None):
        old = SimpleNamespace(
            pk=4,
            file_name=previous or self.june,
            report_generated_at=stored_version or datetime(
                2026, 8, 7, tzinfo=REPORT_TIMEZONE
            ),
        )

        unknown = MagicMock()
        unknown.exists.return_value = False

        history = MagicMock()
        history.order_by.return_value = [old]

        with patch(
            "main.services.octo_report_version.get_latest_order_report",
            return_value=old,
        ), patch(
            "main.services.octo_report_version.MarketplaceImportBatch.objects.filter",
            side_effect=[unknown, history],
        ):
            return validate_order_report_version(
                account_id=2,
                report_generated_at=auto_report_version("MEESHO", filename),
                meesho_filename=filename,
            )

    def test_distinct_same_day_versions(self):
        june = auto_report_version("MEESHO", self.june)
        july = auto_report_version("MEESHO", self.july)

        self.assertEqual((june.hour, june.minute), (11, 11))
        self.assertEqual((july.hour, july.minute), (11, 17))
        self.assertGreater(july, june)

    def test_july_accepted_after_legacy_june(self):
        result = self.validate(self.july)
        self.assertEqual((result.hour, result.minute), (11, 17))

    def test_overlapping_window_rejected(self):
        filename = self.july.replace("11_12-11_17", "11_10-11_17")
        with self.assertRaises(ReportVersionError):
            self.validate(filename)

    def test_identical_window_rejected(self):
        with self.assertRaises(ReportVersionError):
            self.validate(self.june)

    def test_older_window_rejected(self):
        with self.assertRaises(ReportVersionError):
            self.validate(self.june, previous=self.july)

    def test_reference_mismatch_rejected(self):
        filename = self.july.replace("4451056", "9999999")
        with self.assertRaises(ReportVersionError):
            self.validate(filename)

    def test_stored_version_overlap_rejected(self):
        with self.assertRaises(ReportVersionError):
            self.validate(
                self.july,
                stored_version=datetime(
                    2026, 8, 7, 11, 15, tzinfo=REPORT_TIMEZONE
                ),
            )
