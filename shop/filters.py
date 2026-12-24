from django_filters import CharFilter, FilterSet
from rest_framework.filters import BaseFilterBackend

from .models import Product
from .utils import search_products


class ProductFilter(FilterSet):
    """
    FilterSet for Product model.
    This filter allows filtering products based on various fields such as
    name, description, price, stock, category, and tags.
    """

    category = CharFilter(field_name='category__slug')
    tag = CharFilter(field_name='tags__slug')

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        if any(value for name, value in self.form.cleaned_data.items() if name.startswith('tag')):
            # A product with several matching tags is still one product.
            queryset = queryset.distinct()
        return queryset

    class Meta:
        model = Product
        fields = {
            'name': ['exact', 'icontains'],
            'description': ['icontains'],
            'price': ['exact', 'lt', 'gt', 'range'],
            'stock': ['exact', 'lt', 'gt'],
            'category__slug': ['exact'],
            'category__name': ['exact', 'icontains'],
            'tags__name': ['exact', 'icontains'],
        }


class InStockFilterBackend(BaseFilterBackend):
    """
    Leave sold-out products out of lists. They can still be opened, and their owner can restock them.
    """

    def filter_queryset(self, request, queryset, view):
        if view.detail:
            return queryset
        return queryset.filter(stock__gt=0)


class ProductSearchFilterBackend(BaseFilterBackend):
    """
    Custom filter to search products by name and description.
    """

    def filter_queryset(self, request, queryset, view):
        search = request.query_params.get('search', None)
        return search_products(queryset, search)
