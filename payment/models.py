from django.db import models


class Payment(models.Model):
    """
    One attempt to pay for an order. An order can have several, for example when a customer closes the
    payment page and starts again.
    """

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        PAID = 'paid', 'Paid'
        FAILED = 'failed', 'Failed'
        # The money was received, but the order could not be completed with it. Staff have to decide.
        REVIEW = 'review', 'Needs review'
        REFUNDED = 'refunded', 'Refunded'

    order = models.ForeignKey('orders.Order', related_name='payments', on_delete=models.CASCADE)
    gateway = models.CharField(max_length=50)
    track_id = models.CharField(max_length=100, help_text='Identifier of the payment at the gateway.')
    ref_id = models.CharField(max_length=100, blank=True, help_text='Reference number of the bank.')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    refunded_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    note = models.CharField(max_length=255, blank=True, help_text='Why the payment needs a review.')
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created']
        constraints = [
            models.UniqueConstraint(fields=['gateway', 'track_id'], name='unique_gateway_track_id'),
        ]

    def __str__(self):
        return f'{self.gateway} {self.track_id}: {self.get_status_display()}'
