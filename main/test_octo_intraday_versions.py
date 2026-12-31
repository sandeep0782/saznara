from django.test import SimpleTestCase

from main.services.octo_report_timestamp import (
    get_meesho_report_time_window,
    compare_meesho_report_windows,
)


class OctoIntradayVersionTests(SimpleTestCase):

    def window(self, times, ref="5440976"):
        return get_meesho_report_time_window(
            "Orders_2026-12-01_2026-12-31_"
            f"2026-12-31_{times}_{ref}.csv"
        )

    def test_newer_same_day_report(self):
        old = self.window("12_54-12_59")
        new = self.window("16_19-16_24")

        self.assertEqual(
            compare_meesho_report_windows(new, old),
            "newer",
        )

    def test_older_same_day_report(self):
        old = self.window("12_54-12_59")
        new = self.window("16_19-16_24")

        self.assertEqual(
            compare_meesho_report_windows(old, new),
            "older",
        )

    def test_overlapping_windows(self):
        first = self.window("12_54-12_59")
        second = self.window("12_57-13_02")

        self.assertEqual(
            compare_meesho_report_windows(second, first),
            "ambiguous",
        )

    def test_identical_windows(self):
        first = self.window("12_54-12_59")

        self.assertEqual(
            compare_meesho_report_windows(first, first),
            "ambiguous",
        )

    def test_touching_windows(self):
        first = self.window("12_54-12_59")
        second = self.window("12_59-13_04")

        self.assertEqual(
            compare_meesho_report_windows(second, first),
            "ambiguous",
        )

    def test_account_reference_mismatch(self):
        first = self.window("12_54-12_59")
        second = self.window("16_19-16_24", "9999999")

        with self.assertRaises(ValueError):
            compare_meesho_report_windows(second, first)

    def test_invalid_time(self):
        with self.assertRaises(ValueError):
            self.window("25_54-25_59")

    def test_reversed_window(self):
        with self.assertRaises(ValueError):
            self.window("16_24-16_19")

    def test_unverified_timestamp(self):
        result = self.window("12_54-12_59")

        self.assertFalse(result["verified"])
        self.assertEqual(result["source"], "filename")

    def test_duplicate_download_filename(self):
        result = get_meesho_report_time_window(
            "Orders_2026-12-01_2026-12-31_"
            "2026-12-31_12_54-12_59_5440976 (1).csv"
        )

        self.assertEqual(result["report_ref"], "5440976")

    def test_invalid_filename(self):
        with self.assertRaises(ValueError):
            get_meesho_report_time_window("orders.csv")

    def test_invalid_date_range(self):
        with self.assertRaises(ValueError):
            get_meesho_report_time_window(
                "Orders_2026-12-31_2026-12-01_"
                "2026-12-31_12_54-12_59_5440976.csv"
            )
