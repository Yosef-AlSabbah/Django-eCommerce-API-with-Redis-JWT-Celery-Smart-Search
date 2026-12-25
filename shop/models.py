import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, Count, OuterRef, Subquery
from django.db.models.functions import Coalesce
from django.urls import reverse
from slugify import slugify
from taggit.managers import TaggableManager

from .custom_taggit import CustomTaggedItem
from .utils import product_upload_to_unique


class SluggedModel(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100, unique=True)

    class Meta:
        abstract = True


class Category(SluggedModel):
    attributes = models.ManyToManyField('Attribute', blank=True, related_name='categories')

    class Meta:
        verbose_name = "Category"
        verbose_name_plural = "Categories"
        indexes = [
            models.Index(fields=['slug']),
            models.Index(fields=['name']),
        ]
        ordering = ["name"]

    def save(self, *args, **kwargs):
        """
        Auto-generate slug if not set or if name has changed.
        """
        self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse('api-v1:category-detail', kwargs={'slug': self.slug})

    def __str__(self):
        return f"Category: {self.name}"


class ProductQuerySet(models.QuerySet):
    def with_details(self):
        """Load everything that ProductSerializer shows, with the same number of queries for any list."""
        reviews = Review.objects.filter(product=OuterRef('pk')).order_by().values('product')
        return (
            self.select_related('category')
            .prefetch_related('category__attributes', 'tags', 'attributes__attribute')
            .annotate(
                rating_average=Subquery(reviews.annotate(value=Avg('rating')).values('value')),
                rating_count=Coalesce(Subquery(reviews.annotate(value=Count('pk')).values('value')), 0),
            )
        )


class InStockManager(models.Manager.from_queryset(ProductQuerySet)):
    def get_queryset(self):
        return super().get_queryset().filter(stock__gt=0)


class Product(SluggedModel):
    product_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    description = models.TextField()
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal(0))])
    stock = models.IntegerField(validators=[MinValueValidator(0)])
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    thumbnail = models.ImageField(null=True, blank=True, upload_to=product_upload_to_unique)
    category = models.ForeignKey(
        Category,
        related_name="products",
        on_delete=models.CASCADE,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="products",
        on_delete=models.CASCADE,
    )
    objects = ProductQuerySet.as_manager()
    in_stock = InStockManager()
    tags = TaggableManager(through=CustomTaggedItem)

    class Meta:
        verbose_name = "Product"
        verbose_name_plural = "Products"
        indexes = [
            models.Index(fields=['slug']),
            models.Index(fields=['name']),
            models.Index(fields=['category']),
        ]
        ordering = ["name"]

    def save(self, *args, **kwargs):
        """
        Auto-generate slug if not set or if name has changed.
        Includes the current date to ensure uniqueness.
        Handles duplicate slugs by appending a unique identifier.
        """
        from datetime import date

        from django.utils.crypto import get_random_string

        # Leave room for the date and a unique suffix.
        base_slug = f"{slugify(self.name, max_length=80)}-{date.today().strftime('%Y-%m-%d')}"
        if not self.slug:
            self.slug = base_slug
        else:
            try:
                existing = self.__class__.objects.get(pk=self.pk)
            except self.__class__.DoesNotExist:
                existing = None
            if existing and self.name != existing.name:
                self.slug = base_slug

        # Ensure slug uniqueness
        while self.__class__.objects.filter(slug=self.slug).exclude(pk=self.pk).exists():
            self.slug = f"{base_slug}-{get_random_string(6)}"

        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse('api-v1:product-detail', kwargs={'slug': self.slug})

    def __str__(self):
        return f"Product: {self.name} (ID: {self.product_id})"


class Review(models.Model):
    product = models.ForeignKey(Product, related_name="reviews", on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="reviews", on_delete=models.CASCADE)
    rating = models.PositiveSmallIntegerField(
        validators=[
            MinValueValidator(1),
            MaxValueValidator(5),
        ]
    )
    comment = models.TextField(blank=True, null=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Review"
        verbose_name_plural = "Reviews"
        ordering = ["-created"]
        indexes = [
            models.Index(fields=['product']),
            models.Index(fields=['user']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'product'],
                name='unique_user_product_review',
                violation_error_message='A user can only leave one review per product.',
            )
        ]

    def save(self, *args, **kwargs):
        from django.core.exceptions import ValidationError

        if self._state.adding and not self.product.order_items.filter(order__user=self.user).exists():
            raise ValidationError("You can only review products you have purchased.")

        super().save(*args, **kwargs)

    def __str__(self):
        return f"Review by {self.user} for {self.product} - {self.rating} stars"


class Attribute(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name


class ProductAttribute(models.Model):
    product = models.ForeignKey(Product, related_name='attributes', on_delete=models.CASCADE)
    attribute = models.ForeignKey(Attribute, on_delete=models.CASCADE)
    value = models.JSONField()

    class Meta:
        unique_together = ('product', 'attribute')
        indexes = [
            models.Index(fields=['product']),
            models.Index(fields=['attribute']),
        ]

    def __str__(self):
        return f"{self.product.name} - {self.attribute.name}: {self.value}"
