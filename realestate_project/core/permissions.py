from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

ADMIN_GROUP = 'Admin'


def is_admin(user):
    """Admin = superuser or member of the 'Admin' group. Every other logged-in user is Staff."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    if not hasattr(user, '_is_admin'):
        user._is_admin = user.groups.filter(name=ADMIN_GROUP).exists()
    return user._is_admin


def admin_required(view_func):
    """Login required, and the user must be an Admin (otherwise HTTP 403)."""
    @login_required
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not is_admin(request.user):
            raise PermissionDenied
        return view_func(request, *args, **kwargs)
    return wrapper
