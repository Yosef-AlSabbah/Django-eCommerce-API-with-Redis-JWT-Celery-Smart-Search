from django import forms
from django.contrib import admin, messages
from rest_framework.exceptions import ValidationError

from payment.models import Payment

from .models import Order, OrderItem, OrderStatusChange
from .services import cancel_order, change_status


def describe(error):
    details = error.detail.values() if isinstance(error.detail, dict) else error.detail
    return ' '.join(str(detail[0] if isinstance(detail, list) else detail) for detail in details)


class OrderItemInline(admin.TabularInline):
    """
    Inline admin for OrderItem to display items within the Order admin page.
    """

    model = OrderItem
    extra = 0
    autocomplete_fields = ('product',)
    readonly_fields = ('product_name', 'unit_price', 'price')


class ReadOnlyInline(admin.TabularInline):
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class PaymentInline(ReadOnlyInline):
    model = Payment
    fields = ('track_id', 'gateway', 'amount', 'refunded_amount', 'status', 'note', 'created')
    readonly_fields = fields


class StatusChangeInline(ReadOnlyInline):
    model = OrderStatusChange
    fields = ('created', 'status', 'user', 'note')
    readonly_fields = fields


class OrderForm(forms.ModelForm):
    def clean_status(self):
        status = self.cleaned_data['status']
        if self.initial.get('status') == Order.Status.CANCELED != status:
            raise forms.ValidationError('A canceled order cannot be opened again.')
        return status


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
    form = OrderForm
    inlines = [OrderItemInline, PaymentInline, StatusChangeInline]
    readonly_fields = ('subtotal', 'discount_amount', 'total_payable', 'order_id', 'order_date', 'shipping_address')

    def save_model(self, request, obj, form, change):
        # The status is changed in save_related, together with everything that follows from it.
        obj.status = form.initial.get('status', Order.Status.PENDING) if change else Order.Status.PENDING
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        """Update the total after the items were changed, and then the status."""
        super().save_related(request, form, formsets, change)
        # changeform_view runs in a transaction.
        order = Order.objects.select_for_update().get(pk=form.instance.pk)
        order.calculate_total_payable()
        order.save()
        status = Order.Status(form.cleaned_data['status'])
        try:
            if status == Order.Status.CANCELED:
                cancel_order(order.pk, user=request.user)
            else:
                change_status(order, status, user=request.user)
        except ValidationError as error:
            self.message_user(request, f'The status was not changed. {describe(error)}', messages.ERROR)

    def has_delete_permission(self, request, obj=None):
        # Orders are part of the books. Staff cancel them instead.
        return False
