from datetime import date

from django.test import SimpleTestCase

from main.services.octo_report_timestamp import (
    auto_report_version,
    detect_report_timestamp,
    get_meesho_report_time_window,
    compare_meesho_report_windows,
)


class MeeshoFilenamePaddingTests(SimpleTestCase):

    prefix = "Orders_2026-06-01_2026-06-30_2026-08-07_"

    def filename(self, times):
        return self.prefix + times + "_1234567.csv"

    def test_single_digit_minutes(self):
        filename = self.filename("11_6-11_11")

        version = auto_report_version("MEESHO", filename)
        detected = detect_report_timestamp("MEESHO", filename)
        window = get_meesho_report_time_window(filename)

        self.assertEqual(version.date(), date(2026, 8, 7))
        self.assertTrue(detected["detected"])
        self.assertEqual(window["window_start"].hour, 11)
        self.assertEqual(window["window_start"].minute, 6)
        self.assertEqual(window["window_end"].minute, 11)
        self.assertFalse(window["verified"])

    def test_single_digit_hours_and_minutes(self):
        filename = self.filename("9_5-9_10")

        self.assertTrue(
            detect_report_timestamp("MEESHO", filename)["detected"]
        )
        self.assertEqual(
            get_meesho_report_time_window(filename)["window_start"].hour,
            9,
        )
        self.assertEqual(
            auto_report_version("MEESHO", filename).date(),
            date(2026, 8, 7),
        )

    def test_padded_and_unpadded_windows_match(self):
        padded = get_meesho_report_time_window(
            self.filename("11_06-11_11")
        )
        unpadded = get_meesho_report_time_window(
            self.filename("11_6-11_11")
        )

        self.assertEqual(padded, unpadded)
        self.assertEqual(
            compare_meesho_report_windows(unpadded, padded),
            "ambiguous",
        )

    def test_invalid_minutes_rejected(self):
        filename = self.filename("11_65-11_70")

        self.assertFalse(
            detect_report_timestamp("MEESHO", filename)["detected"]
        )

        with self.assertRaises(ValueError):
            auto_report_version("MEESHO", filename)

        with self.assertRaises(ValueError):
            get_meesho_report_time_window(filename)

    def test_reversed_time_window_rejected(self):
        filename = self.filename("11_11-11_6")

        with self.assertRaises(ValueError):
            auto_report_version("MEESHO", filename)

        with self.assertRaises(ValueError):
            get_meesho_report_time_window(filename)
