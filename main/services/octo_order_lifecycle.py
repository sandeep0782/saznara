"""Conservative OCTO order lifecycle validation."""


class OrderLifecycleError(ValueError):
    """Invalid or conflicting order lifecycle transition."""


FORWARD_STATUSES = (
    "created",
    "confirmed",
    "ready_to_ship",
    "shipped",
    "delivered",
)

RTO_STATUSES = {
    "rto_initiated",
    "rto_locked",
    "rto_ofd",
    "rto_delivery_failed",
    "rto_complete",
}

KNOWN_ITEM_STATUSES = (
    set(FORWARD_STATUSES)
    | RTO_STATUSES
    | {"unknown", "cancelled", "customer_return", "lost"}
)


ALLOWED_TRANSITIONS = {
    "unknown": KNOWN_ITEM_STATUSES - {"unknown"},

    "created": {
        "confirmed",
        "ready_to_ship",
        "shipped",
        "delivered",
        "cancelled",
        "customer_return",
        "lost",
    } | RTO_STATUSES,

    "confirmed": {
        "ready_to_ship",
        "shipped",
        "delivered",
        "cancelled",
        "customer_return",
        "lost",
    } | RTO_STATUSES,

    "ready_to_ship": {
        "shipped",
        "delivered",
        "cancelled",
        "customer_return",
        "lost",
    } | RTO_STATUSES,

    "shipped": {
        "delivered",
        "customer_return",
        "lost",
    } | RTO_STATUSES,

    "delivered": {
        "customer_return",
    },

    "rto_initiated": {
        "rto_locked",
        "rto_ofd",
        "rto_delivery_failed",
        "rto_complete",
        "lost",
    },

    "rto_locked": {
        "rto_ofd",
        "rto_delivery_failed",
        "rto_complete",
        "lost",
    },

    "rto_ofd": {
        "rto_delivery_failed",
        "rto_complete",
        "lost",
    },

    "rto_delivery_failed": {
        "rto_ofd",
        "rto_complete",
        "lost",
    },

    "rto_complete": set(),
    "customer_return": set(),
    "cancelled": set(),
    "lost": set(),
}


def validate_status_transition(current_status, incoming_status):
    """Allow valid progress and reject unexplained regressions."""

    if current_status not in KNOWN_ITEM_STATUSES:
        raise OrderLifecycleError(
            f"Unsupported existing status: {current_status}."
        )

    if incoming_status not in KNOWN_ITEM_STATUSES:
        raise OrderLifecycleError(
            f"Unsupported incoming status: {incoming_status}."
        )

    if current_status == incoming_status:
        return current_status

    if incoming_status in ALLOWED_TRANSITIONS.get(
        current_status, set()
    ):
        return incoming_status

    raise OrderLifecycleError(
        f"Order status transition requires review: "
        f"{current_status} -> {incoming_status}."
    )


def aggregate_order_status(statuses):
    """Calculate order status from all stored order items."""

    statuses = set(statuses)

    if not statuses:
        return "unknown"

    if not statuses.issubset(KNOWN_ITEM_STATUSES):
        raise OrderLifecycleError(
            "Unsupported order item status."
        )

    if len(statuses) == 1:
        return next(iter(statuses))

    return "mixed"
