"""Give orders that were already delivered a delivered_at stamp.

0014 added the field, and Order.save() stamps it on the first transition into
DELIVERED — but every order delivered before that deploy has NULL, which the
claim window reads as "never delivered", i.e. no claim possible at all.

`updated_at` is the best proxy we have: for the large majority of delivered
orders the delivery status change is the last thing that touched the row. It is
not exact — an order delivered weeks ago whose row was edited yesterday will
land on yesterday's date and so get an open two-day window. That is deliberate
and safe: a claim only starts a review, and no exchange is granted until a
human has verified the parcel-opening video.

Reverse clears the field rather than guessing a different value.
"""

from django.db import migrations
from django.db.models import F


def backfill(apps, schema_editor):
    Order = apps.get_model('orders', 'Order')
    Order.objects.filter(status='DELIVERED', delivered_at__isnull=True).update(
        delivered_at=F('updated_at')
    )


def clear(apps, schema_editor):
    Order = apps.get_model('orders', 'Order')
    Order.objects.filter(delivered_at__isnull=False).update(delivered_at=None)


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0014_order_delivered_at_returnrequest_returnrequestphoto_and_more'),
    ]

    operations = [
        migrations.RunPython(backfill, clear),
    ]
