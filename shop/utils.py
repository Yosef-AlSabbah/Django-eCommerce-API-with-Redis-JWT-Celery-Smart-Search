from django.contrib.postgres.search import TrigramSimilarity
from django.db import connections
from django.db.models import Q

from ecommerce_api.utils.file_handling import upload_to_unique


def product_upload_to_unique(instance, filename):
    """
    Generate a unique file name for the product image.
    """
    return upload_to_unique(instance, filename, directory="products/")


def search_products(queryset, search_term):
    """
    Find products whose name or description contains the term.
    PostgreSQL also finds names that are only similar, and returns the best matches first.
    """
    if not search_term:
        return queryset
    contains = Q(name__icontains=search_term) | Q(description__icontains=search_term)
    if connections[queryset.db].vendor == 'postgresql':
        return (
            queryset.annotate(
                name_similarity=TrigramSimilarity('name', search_term),
            )
            .filter(Q(name_similarity__gt=0.1) | contains)
            .order_by('-name_similarity')
        )
    return queryset.filter(contains)
