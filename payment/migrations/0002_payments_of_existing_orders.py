from django.db import migrations


def create_payments(apps, schema_editor):
    """Orders used to hold their last payment themselves. Keep those payments, so they can still be confirmed."""
    Order = apps.get_model('orders', 'Order')
    Payment = apps.get_model('payment', 'Payment')

    statuses = {'success': 'paid', 'failed': 'failed'}
    orders = Order.objects.exclude(payment_track_id='')
    Payment.objects.bulk_create(
        (
            Payment(
                order_id=order.pk,
                gateway=order.payment_gateway or 'zibal',
                track_id=order.payment_track_id,
                ref_id=order.payment_ref_id,
                amount=order.total_payable,
                status=statuses.get(order.payment_status, 'pending'),
            )
            for order in orders.iterator()
        ),
        ignore_conflicts=True,
        batch_size=1000,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('payment', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(create_payments, migrations.RunPython.noop, elidable=True),
    ]
