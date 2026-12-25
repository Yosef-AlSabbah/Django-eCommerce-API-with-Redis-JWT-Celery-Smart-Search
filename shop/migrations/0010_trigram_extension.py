from django.contrib.postgres.operations import TrigramExtension
from django.db import migrations


class Migration(migrations.Migration):
    """
    Product search uses pg_trgm. The owner of a PostgreSQL 13+ database may create the extension;
    otherwise ask a database administrator to run `CREATE EXTENSION pg_trgm` first.
    """

    dependencies = [
        ('shop', '0009_alter_productattribute_value_and_more'),
    ]

    operations = [
        TrigramExtension(),
    ]
