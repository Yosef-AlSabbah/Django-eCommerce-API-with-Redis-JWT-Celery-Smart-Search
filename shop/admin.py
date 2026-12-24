from django.contrib import admin

from .models import Attribute, Category, Product, ProductAttribute, Review


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug')
    search_fields = ('name',)
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Attribute)
class AttributeAdmin(admin.ModelAdmin):
    list_display = ('name', 'description')
    search_fields = ('name',)


class ProductAttributeInline(admin.TabularInline):
    model = ProductAttribute
    extra = 0
    autocomplete_fields = ('attribute',)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'price', 'stock', 'category', 'slug')
    list_filter = ('category', 'tags')
    search_fields = ('name', 'description', 'category__name', 'tags__name')
    prepopulated_fields = {'slug': ('name',)}
    autocomplete_fields = ('category',)
    list_select_related = ('category',)
    inlines = [ProductAttributeInline]


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ('product', 'user', 'rating', 'created')
    list_filter = ('rating', 'created')
    search_fields = ('product__name', 'user__username', 'comment')
    list_select_related = ('product', 'user')
    autocomplete_fields = ('product', 'user')
