"""OCTO report timestamp suggestions.

Filename timestamps are suggestions, not verified generation times.
"""

import re
from datetime import datetime
from pathlib import Path

from main.services.octo_report_version import (
    REPORT_TIMEZONE,
)


MEESHO_ORDER_PATTERN = re.compile(
    r"^Orders_"
    r"(?P<period_start>\d{4}-\d{2}-\d{2})_"
    r"(?P<period_end>\d{4}-\d{2}-\d{2})_"
    r"(?P<report_date>\d{4}-\d{2}-\d{2})_"
    r"(?P<first_time>\d{1,2}_\d{1,2})-"
    r"(?P<second_time>\d{1,2}_\d{1,2})_"
    r"(?P<reference>\d+)\.csv$",
    re.IGNORECASE,
)


def detect_report_timestamp(marketplace, filename):
    """Extract unverified timestamp candidates."""

    result = {
        "detected": False,
        "marketplace": str(marketplace).upper(),
        "source": "unknown",
        "verified": False,
        "requires_confirmation": True,
        "report_generated_at": None,
        "period_start": None,
        "period_end": None,
        "candidates": [],
    }

    if result["marketplace"] != "MEESHO":
        return result

    filename = Path(str(filename)).name

    match = MEESHO_ORDER_PATTERN.fullmatch(filename)

    if not match:
        return result

    try:
        period_start = datetime.strptime(
            match.group("period_start"),
            "%Y-%m-%d",
        ).date()

        period_end = datetime.strptime(
            match.group("period_end"),
            "%Y-%m-%d",
        ).date()

        if period_start > period_end:
            return result

        candidates = []

        for field in ("first_time", "second_time"):

            timestamp = datetime.strptime(
                match.group("report_date")
                + " "
                + match.group(field),
                "%Y-%m-%d %H_%M",
            ).replace(tzinfo=REPORT_TIMEZONE)

            candidates.append({
                "label": field,
                "timestamp": timestamp.isoformat(),
                "verified": False,
            })

    except ValueError:
        return result

    result.update({
        "detected": True,
        "source": "filename",
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "candidates": candidates,
    })

    return result

def auto_report_version(marketplace, filename):
    """Use filename-derived ordering keys, not verified generation times."""
    import re
    from datetime import date, datetime, time
    from zoneinfo import ZoneInfo

    name = filename.rsplit("/", 1)[-1]
    if marketplace == "MEESHO":
        pattern = (
            r"Orders_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})_"
            r"(\d{4}-\d{2}-\d{2})_(\d{1,2})_(\d{1,2})-(\d{1,2})_(\d{1,2})_"
            r"\d+(?: *\(\d+\))*\.(?:csv|xlsx|xls)"
        )
        m = re.fullmatch(pattern, name, re.I)
        if m:
            try:
                start, end, day = map(date.fromisoformat, m.group(1, 2, 3))
                first = time(int(m[4]), int(m[5]))
                second = time(int(m[6]), int(m[7]))
                if start <= end <= day and first <= second:
                    return datetime.combine(day, second, ZoneInfo("Asia/Kolkata"))
            except ValueError:
                pass
    elif marketplace == "MYNTRA":
        m = re.fullmatch(
            r"[A-Za-z0-9]+_(\d{4}-\d{2}-\d{2})_MDirect_Orders_Report_"
            r"\d+_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})"
            r"(?: *\(\d+\))*\.(?:csv|xlsx|xls)", name, re.I
        )
        if m:
            try:
                day, start, end = map(date.fromisoformat, m.group(1, 2, 3))
                if start <= end <= day:
                    return datetime.combine(day, time.min, ZoneInfo("Asia/Kolkata"))
            except ValueError:
                pass
    raise ValueError(
        "Report date could not be identified. Upload the original marketplace "
        "report with its original filename."
    )


def get_meesho_report_time_window(filename):
    """Extract the unverified time window from an original report filename."""
    from datetime import date, datetime, time

    name = Path(str(filename)).name

    pattern = (
        r"Orders_(\d{4}-\d{2}-\d{2})_"
        r"(\d{4}-\d{2}-\d{2})_"
        r"(\d{4}-\d{2}-\d{2})_"
        r"(\d{1,2})_(\d{1,2})-"
        r"(\d{1,2})_(\d{1,2})_"
        r"(\d+)(?: *\(\d+\))*\.(?:csv|xlsx|xls)"
    )

    match = re.fullmatch(pattern, name, re.I)

    if not match:
        raise ValueError("Invalid Meesho report filename.")

    start, end, day = map(
        date.fromisoformat,
        match.group(1, 2, 3),
    )

    first = time(int(match[4]), int(match[5]))
    second = time(int(match[6]), int(match[7]))

    if not start <= end <= day:
        raise ValueError("Invalid report date range.")

    if first > second:
        raise ValueError("Ambiguous report time window.")

    return {
        "period_start": start,
        "period_end": end,
        "window_start": datetime.combine(
            day, first, REPORT_TIMEZONE
        ),
        "window_end": datetime.combine(
            day, second, REPORT_TIMEZONE
        ),
        "report_ref": match[8],
        "source": "filename",
        "verified": False,
    }


def compare_meesho_report_windows(incoming, existing):
    """Compare non-overlapping filename time windows."""

    if incoming["report_ref"] != existing["report_ref"]:
        raise ValueError("Report account reference mismatch.")

    if incoming["window_start"] > existing["window_end"]:
        return "newer"

    if incoming["window_end"] < existing["window_start"]:
        return "older"

    return "ambiguous"
