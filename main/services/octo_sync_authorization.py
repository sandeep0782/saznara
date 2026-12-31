
"""
OCTO synchronization authorization.

Fail closed when marketplace access or capabilities
have not been explicitly configured.
"""

from django.utils import timezone

from main.models import (
    OctoConnectionCapability,
    OctoMarketplaceConnection,
)


class OctoSyncAuthorizationError(Exception):

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def validate_sync_capability(
    capability_id,
    *,
    account_id,
    unattended=False,
):
    try:
        capability = (
            OctoConnectionCapability.objects
            .select_related(
                "connection__account__seller__user"
            )
            .get(
                pk=capability_id,
                connection__account_id=account_id,
            )
        )

    except OctoConnectionCapability.DoesNotExist:
        raise OctoSyncAuthorizationError(
            "CAPABILITY_NOT_FOUND"
        )

    connection = capability.connection
    account = connection.account
    seller = account.seller
    user = seller.user

    if not account.is_active:
        raise OctoSyncAuthorizationError(
            "MARKETPLACE_ACCOUNT_INACTIVE"
        )

    if (
        not seller.is_active
        or not seller.is_approved
        or seller.user_role != "Supplier"
    ):
        raise OctoSyncAuthorizationError(
            "SELLER_NOT_AUTHORIZED"
        )

    if not user or not user.is_active:
        raise OctoSyncAuthorizationError(
            "USER_INACTIVE"
        )

    if not connection.is_enabled:
        raise OctoSyncAuthorizationError(
            "CONNECTION_DISABLED"
        )

    if (
        connection.status
        != OctoMarketplaceConnection.Status.AUTHORIZED
    ):
        raise OctoSyncAuthorizationError(
            "MARKETPLACE_AUTHORIZATION_REQUIRED"
        )

    if not connection.authorized_at:
        raise OctoSyncAuthorizationError(
            "AUTHORIZATION_NOT_VERIFIED"
        )

    if (
        connection.expires_at
        and connection.expires_at <= timezone.now()
    ):
        raise OctoSyncAuthorizationError(
            "MARKETPLACE_AUTHORIZATION_EXPIRED"
        )

    if not capability.is_enabled:
        raise OctoSyncAuthorizationError(
            "CAPABILITY_DISABLED"
        )

    if (
        capability.status
        != OctoConnectionCapability.Status.SUPPORTED
    ):
        raise OctoSyncAuthorizationError(
            "CAPABILITY_NOT_SUPPORTED"
        )

    if unattended:

        if (
            connection.method
            != OctoMarketplaceConnection.Method.API
        ):
            raise OctoSyncAuthorizationError(
                "UNATTENDED_METHOD_NOT_SUPPORTED"
            )

        if not capability.supports_unattended:
            raise OctoSyncAuthorizationError(
                "UNATTENDED_SYNC_NOT_SUPPORTED"
            )

    return capability
