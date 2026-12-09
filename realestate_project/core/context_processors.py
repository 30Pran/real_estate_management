from django.conf import settings
from django.contrib.auth import get_user_model

from .permissions import is_admin


def roles(request):
    admin = is_admin(request.user)
    return {
        'is_admin': admin,
        'allow_registration': getattr(settings, 'ALLOW_REGISTRATION', True),
        'pending_users': get_user_model().objects.filter(is_active=False).count() if admin else 0,
    }
