from django.db import migrations

INDEXES = {
    # The expression of SEARCH_VECTOR in shop/utils.py
    'shop_product_search': """
        CREATE INDEX shop_product_search ON shop_product USING gin ((
            setweight(to_tsvector('english'::regconfig, COALESCE(name, '')), 'A')
            || setweight(to_tsvector('english'::regconfig, COALESCE(description, '')), 'B')
        ))""",
    # For `icontains`
    'shop_product_name_trigram': """
        CREATE INDEX shop_product_name_trigram ON shop_product USING gin (UPPER(name::text) gin_trgm_ops)""",
}


def create(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        for statement in INDEXES.values():
            schema_editor.execute(statement)


def drop(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        for name in INDEXES:
            schema_editor.execute(f'DROP INDEX IF EXISTS {name}')


class Migration(migrations.Migration):
    dependencies = [
        ('shop', '0011_wishlist'),
    ]

    operations = [
        migrations.RunPython(create, drop, elidable=False),
    ]
