import re

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector, TrigramWordSimilarity
from django.db import connections
from django.db.models import Q, Value

from ecommerce_api.utils.file_handling import upload_to_unique


def product_upload_to_unique(instance, filename):
    """
    Generate a unique file name for the product image.
    """
    return upload_to_unique(instance, filename, directory="products/")


# shop/migrations/0012 creates an index for exactly this expression.
SEARCH_CONFIG = 'english'
SEARCH_VECTOR = SearchVector('name', weight='A', config=SEARCH_CONFIG) + SearchVector(
    'description', weight='B', config=SEARCH_CONFIG
)


def search_products(queryset, search_term):
    """
    Find products by name and description, the best matches first.

    On PostgreSQL every word has to occur in some form ("shoe" finds "Shoes"), or the name contains the
    term. If nothing matches, names that are only similar are returned, which forgives typing mistakes.
    Other databases just look for the term.
    """
    search_term = (search_term or '').replace('\x00', '').strip()
    if not search_term:
        return queryset
    if connections[queryset.db].vendor != 'postgresql':
        return queryset.filter(Q(name__icontains=search_term) | Q(description__icontains=search_term))

    matches = Q(name__icontains=search_term)
    rank = Value(0.0)
    words = re.findall(r'\w+', search_term)
    if words:
        # `:*` also matches the beginning of a word, for suggestions while somebody is typing.
        query = SearchQuery(' & '.join(f"'{word}':*" for word in words), search_type='raw', config=SEARCH_CONFIG)
        matches |= Q(search=query)
        rank = SearchRank(SEARCH_VECTOR, query)

    queryset = queryset.annotate(name_similarity=TrigramWordSimilarity(search_term, 'name'))
    found = queryset.alias(search=SEARCH_VECTOR).filter(matches)
    if found.exists():
        return found.annotate(search_rank=rank).order_by('-search_rank', '-name_similarity', 'name')
    return queryset.filter(name_similarity__gt=0.3).order_by('-name_similarity', 'name')
