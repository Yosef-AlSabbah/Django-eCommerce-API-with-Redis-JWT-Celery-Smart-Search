from django.contrib import admin

from .models import Order, OrderItem


class OrderItemInline(admin.TabularInline):
    """
    Inline admin for OrderItem to display items within the Order admin page.
    """

    model = OrderItem
    extra = 0
    autocomplete_fields = ('product',)
    readonly_fields = ('product_name', 'unit_price', 'price')


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    """
    Admin configuration for managing the Order model in the Django admin interface.

    This class customizes the display, filtering, searching, and ordering of orders,
    and includes inline management of associated OrderItems.
    """

    list_display = ('order_id', 'user', 'status', 'order_date', 'updated', 'total_payable')
    list_filter = ('status', 'order_date', 'updated')
    search_fields = ('user__username', 'order_id')
    ordering = ('-order_date',)
    inlines = [OrderItemInline]
    readonly_fields = ('subtotal', 'discount_amount', 'total_payable', 'order_id', 'order_date', 'shipping_address')

    def save_related(self, request, form, formsets, change):
        """Update the total after the items were changed."""
        super().save_related(request, form, formsets, change)
        order = form.instance
        order.calculate_total_payable()
        order.save()
