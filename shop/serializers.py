from django.db import transaction
from django.db.models import Avg, Count, Q
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from slugify import slugify

from .models import Attribute, Category, Product, ProductAttribute, Review, WishlistItem
from .recommender import Recommender

RECOMMENDED_PRODUCTS = 10


class AttributeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attribute
        fields = ['name', 'description']


class CategorySerializer(serializers.ModelSerializer):
    slug = serializers.ReadOnlyField()
    attributes = AttributeSerializer(many=True, read_only=True)

    class Meta:
        model = Category
        fields = ['name', 'slug', 'attributes']

    def validate_name(self, value):
        # The slug is made from the name and has to be unique.
        slug = slugify(value)
        if not slug:
            raise serializers.ValidationError('The name needs at least one letter or number.')
        if Category.objects.filter(slug=slug).exclude(pk=getattr(self.instance, 'pk', None)).exists():
            raise serializers.ValidationError('A category with this name already exists.')
        return value


class ProductAttributeSerializer(serializers.ModelSerializer):
    attribute = AttributeSerializer()

    class Meta:
        model = ProductAttribute
        fields = ['attribute', 'value']


class TagListField(serializers.ListField):
    """Tag names. Reads the tags that were already loaded with the product."""

    child = serializers.CharField(max_length=100)

    def get_attribute(self, product):
        return [tag.name for tag in product.tags.all()]


class ProductSerializer(serializers.ModelSerializer):
    category = serializers.SlugRelatedField(slug_field='slug', queryset=Category.objects.all(), write_only=True)
    category_detail = CategorySerializer(source='category', read_only=True)
    tags = TagListField(required=False)
    rating = serializers.SerializerMethodField()
    slug = serializers.ReadOnlyField()
    thumbnail = serializers.ImageField(
        allow_null=True, required=False, use_url=True, max_length=255, help_text="URL of the product thumbnail image."
    )
    detail_url = serializers.URLField(source='get_absolute_url', read_only=True)
    attributes = ProductAttributeSerializer(many=True, read_only=True)
    attributes_data = serializers.ListField(child=serializers.DictField(), write_only=True, required=False)

    @extend_schema_field(serializers.DictField(child=serializers.FloatField()))
    def get_rating(self, obj):
        if not hasattr(obj, 'rating_count'):
            # A product that was not loaded with `with_details()`, for example a new one.
            rating = obj.reviews.aggregate(average=Avg('rating'), count=Count('pk'))
            return {"average": float(rating['average'] or 0), "count": rating['count']}
        return {"average": float(obj.rating_average or 0), "count": obj.rating_count}

    def validate_attributes_data(self, value):
        attributes = {}
        for item in value:
            name = item.get('attribute_name')
            if not name or item.get('value') is None:
                continue
            if not isinstance(name, str) or len(name) > 100:
                raise serializers.ValidationError('An attribute name is a text of up to 100 characters.')
            if name in attributes:
                raise serializers.ValidationError(f'The attribute "{name}" was given more than once.')
            attributes[name] = item['value']
        return attributes

    def to_internal_value(self, data):
        if self.instance is None and 'category' not in data:
            raise serializers.ValidationError({'category': 'This field is required when creating a product.'})
        return super().to_internal_value(data)

    def create(self, validated_data):
        return self.save_with_relations(super().create, validated_data)

    def update(self, instance, validated_data):
        return self.save_with_relations(
            lambda data: super(ProductSerializer, self).update(instance, data), validated_data
        )

    @transaction.atomic
    def save_with_relations(self, save, validated_data):
        tags = validated_data.pop('tags', None)
        attributes = validated_data.pop('attributes_data', None)
        product = save(validated_data)
        if tags is not None:
            product.tags.set(tags)
        if attributes is not None:
            product.attributes.all().delete()
            for name, value in attributes.items():
                attribute, _ = Attribute.objects.get_or_create(name=name)
                ProductAttribute.objects.create(product=product, attribute=attribute, value=value)
        # The response has to show the new tags and attributes.
        product._prefetched_objects_cache = {}
        return product

    class Meta:
        model = Product
        fields = [
            'product_id',
            'name',
            'slug',
            'description',
            'price',
            'stock',
            'thumbnail',
            'detail_url',
            'category',
            'category_detail',
            'tags',
            'rating',
            'attributes',
            'attributes_data',
        ]


class WishlistItemSerializer(serializers.ModelSerializer):
    product_id = serializers.PrimaryKeyRelatedField(source='product', queryset=Product.objects.all(), write_only=True)
    product = ProductSerializer(read_only=True)

    class Meta:
        model = WishlistItem
        fields = ['product_id', 'product', 'created']


class ReviewSerializer(serializers.ModelSerializer):
    user = serializers.ReadOnlyField(source='user.username')

    class Meta:
        model = Review
        fields = ['id', 'user', 'rating', 'comment', 'created']
        read_only_fields = ['created']


class ProductDetailSerializer(ProductSerializer):
    recommended_products = serializers.SerializerMethodField()
    reviews = serializers.SerializerMethodField()

    @extend_schema_field(ReviewSerializer(many=True))
    def get_reviews(self, obj):
        reviews = obj.reviews.select_related('user')
        return ReviewSerializer(reviews, many=True, context=self.context).data

    @extend_schema_field(ProductSerializer(many=True))
    def get_recommended_products(self, obj):
        """Products that were bought together with this one, then others with the same category or tags."""
        products = Recommender().suggest_products_for([obj], max_results=5)
        shown = [obj.pk, *(product.pk for product in products)]
        similar = (
            Product.in_stock.with_details()
            .filter(Q(category=obj.category) | Q(tags__in=obj.tags.all()))
            .exclude(pk__in=shown)
            .distinct()[: RECOMMENDED_PRODUCTS - len(products)]
        )
        return ProductSerializer([*products, *similar], many=True, context=self.context).data

    class Meta(ProductSerializer.Meta):
        fields = ProductSerializer.Meta.fields + ['recommended_products', 'reviews']
