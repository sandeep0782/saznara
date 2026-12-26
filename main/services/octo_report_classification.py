
"""Header-based marketplace order report classification."""

from main.services.octo_processors import (
    meesho,
    myntra,
    flipkart,
)

from main.services.octo_processors import amazon

from main.services.octo_processors import nykaa

ORDER_PROCESSORS = {
    "MEESHO": meesho,
    "MYNTRA": myntra,
    "FLIPKART": flipkart,
    "AMAZON": amazon,
    "NYKAA": nykaa,
}


class ReportClassificationError(ValueError):
    pass


def classify_report(marketplace, requested_type, sheets):

    recognized = []

    for sheet in sheets:

        for name, processor in ORDER_PROCESSORS.items():

            if processor.recognize_order_report(
                sheet["header"]
            ):

                recognized.append({
                    "marketplace": name,
                    "sheet_index": sheet["sheet_index"],
                    "sheet_name": sheet["sheet_name"],
                    "data_rows": sheet["data_rows"],
                    "processor": processor.PROCESSOR_NAME,
                    "processor_version": processor.PROCESSOR_VERSION,
                })

    foreign = {
        sheet["marketplace"]
        for sheet in recognized
        if sheet["marketplace"] != marketplace
    }

    if foreign:

        raise ReportClassificationError(
            "Report headers belong to "
            + ", ".join(sorted(foreign))
            + ". Select the correct marketplace account."
        )

    detected_type = "orders" if recognized else None

    if requested_type == "auto":

        report_type = detected_type or "other"

    else:

        report_type = requested_type

    data_rows = sum(
        sheet["data_rows"]
        for sheet in recognized
    )

    return {
        "requested_type": requested_type,
        "report_type": report_type,
        "detected_type": detected_type,
        "recognized_sheets": recognized,
        "recognized_data_rows": data_rows,
        "header_only": bool(recognized) and data_rows == 0,
        "manual_override": bool(
            detected_type
            and requested_type not in {
                "auto",
                detected_type,
            }
        ),
        "status": (
            "recognized"
            if recognized else "unrecognized"
        ),
    }
