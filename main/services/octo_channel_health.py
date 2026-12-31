"""Pure connection state; never equates OCTO authorization with marketplace access."""
from datetime import timedelta

HEARTBEAT_MAX_AGE = timedelta(minutes=15)
MARKETPLACE_CAPABILITIES = {
    "MEESHO": {"report_transfer": True, "direct_orders": False},
    "MYNTRA": {"report_transfer": False, "direct_orders": False},
    "AMAZON": {"report_transfer": False, "direct_orders": False},
    "FLIPKART": {"report_transfer": False, "direct_orders": False},
    "NYKAA": {"report_transfer": False, "direct_orders": False},
    "AJIO": {"report_transfer": False, "direct_orders": False},
    "JIOMART": {"report_transfer": False, "direct_orders": False},
    "SNAPDEAL": {"report_transfer": False, "direct_orders": False},
    "FIRSTCRY": {"report_transfer": False, "direct_orders": False},
}

def connection_state(active, supported, enabled, expires, verified, issued, now):
    if not active:
        return "Account inactive", "secondary", None
    if not supported:
        return "Browser transfer unavailable", "secondary", None
    if enabled is None:
        return "Not paired", "secondary", None
    if not enabled:
        return "Disconnected", "secondary", None
    if expires is None or expires <= now:
        return "Authorization expired", "danger", None
    # A verification recorded before token rotation is not proof of this credential.
    if verified is None or issued is None or verified < issued or verified > now:
        return "Paired · not verified", "warning", None
    if now - verified > HEARTBEAT_MAX_AGE:
        return "Verification overdue", "warning", verified
    return "Recently verified", "success", verified

def transfer_state(status):
    return {
        "processed": ("Processed", "success"),
        "duplicate": ("Duplicate · no new import", "secondary"),
        "stored": ("Stored · not processed", "warning"),
        "received": ("Received · awaiting outcome", "warning"),
        "rejected": ("Rejected", "danger"),
        "failed": ("Failed", "danger"),
    }.get(status, ("No transfers yet" if not status else "Unknown outcome", "secondary"))
