from django.contrib import admin

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('track_id', 'gateway', 'order', 'amount', 'status', 'created')
    list_filter = ('status', 'gateway', 'created')
    search_fields = ('track_id', 'ref_id', 'order__order_id', 'order__user__email')
    list_select_related = ('order__user',)
    readonly_fields = ('order', 'gateway', 'track_id', 'ref_id', 'amount', 'refunded_amount', 'created', 'updated')

    def has_add_permission(self, request):
        return False
