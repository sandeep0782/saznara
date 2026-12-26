from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def unauthenticated_user(view_func):
    """
    Allow only users who are not logged in.
    """

    @wraps(view_func)
    def wrapper_func(request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("home")

        return view_func(request, *args, **kwargs)

    return wrapper_func


def allowed_users(allowed_roles=None):
    """
    Allow users belonging to any of the specified Django groups.
    Superusers are always allowed.
    """
    if allowed_roles is None:
        allowed_roles = []

    def decorator(view_func):
        @wraps(view_func)
        def wrapper_func(request, *args, **kwargs):

            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())

            if request.user.is_superuser:
                return view_func(request, *args, **kwargs)

            has_permission = request.user.groups.filter(name__in=allowed_roles).exists()

            if not has_permission:
                raise PermissionDenied

            return view_func(request, *args, **kwargs)

        return wrapper_func

    return decorator


def admin_only(view_func):
    """
    Allow Django superusers and members of the Admin group.
    """

    @wraps(view_func)
    def wrapper_function(request, *args, **kwargs):

        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        is_admin = (
            request.user.is_superuser
            or request.user.groups.filter(name="Admin").exists()
        )

        if not is_admin:
            raise PermissionDenied

        return view_func(request, *args, **kwargs)

    return wrapper_function
