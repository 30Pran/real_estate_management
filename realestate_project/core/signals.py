from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver

from .models import Customer
from .services import invalidate_customer_cache


@receiver([post_save, post_delete], sender=Customer)
def clear_customer_cache(sender, **kwargs):
    invalidate_customer_cache()