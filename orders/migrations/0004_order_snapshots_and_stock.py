import django.db.models.deletion
from django.db import migrations, models
from django.db.models import OuterRef, Subquery


def fill_existing_orders(apps, schema_editor):
    """
    Give existing orders a copy of what they refer to. The API took the stock when it created an order,
    so the items of existing orders are marked as already taken.
    """
    Order = apps.get_model('orders', 'Order')
    OrderItem = apps.get_model('orders', 'OrderItem')
    Product = apps.get_model('shop', 'Product')

    product = Product.objects.filter(pk=OuterRef('product_id'))
    OrderItem.objects.filter(product__isnull=False).update(
        product_name=Subquery(product.values('name')[:1]),
        unit_price=Subquery(product.values('price')[:1]),
    )
    Order.objects.update(stock_reserved=True)

    fields = ('province', 'city', 'city_code', 'postal_code', 'full_address', 'receiver_name', 'receiver_phone')
    for order in Order.objects.filter(address__isnull=False).select_related('address').iterator():
        order.shipping_address = {field: getattr(order.address, field) for field in fields}
        order.save(update_fields=['shipping_address'])


class Migration(migrations.Migration):

    dependencies = [
        ('account', '0002_address'),
        ('orders', '0003_remove_order_quantity_remove_order_stripe_id_and_more'),
        ('shop', '0010_trigram_extension'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='shipping_address',
            field=models.JSONField(
                blank=True, default=dict, editable=False,
                help_text='Copy of the address at the time of the order. It stays when the customer edits or deletes it.',
            ),
        ),
        migrations.AddField(
            model_name='order',
            name='stock_reserved',
            field=models.BooleanField(
                default=False, editable=False, help_text='Whether the items were already taken from the stock.'
            ),
        ),
        migrations.AddField(
            model_name='orderitem',
            name='product_name',
            field=models.CharField(blank=True, default='', editable=False, max_length=100),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='orderitem',
            name='unit_price',
            field=models.DecimalField(
                decimal_places=2, editable=False, help_text='Price of one unit when it was ordered.', max_digits=10,
                null=True,
            ),
        ),
        migrations.AlterField(
            model_name='orderitem',
            name='product',
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='order_items', to='shop.product'
            ),
        ),
        migrations.RunPython(fill_existing_orders, migrations.RunPython.noop, elidable=True),
    ]
