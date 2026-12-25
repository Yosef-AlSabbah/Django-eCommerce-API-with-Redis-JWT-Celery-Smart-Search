import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

User = get_user_model()


class Command(BaseCommand):
    help = (
        'Create an active superuser without prompts. The password comes from --password or from '
        'DJANGO_SUPERUSER_PASSWORD. Only with DEBUG=True it defaults to "admin".'
    )

    def add_arguments(self, parser):
        parser.add_argument('--email', default=os.environ.get('DJANGO_SUPERUSER_EMAIL', 'admin@admin.com'))
        parser.add_argument('--username', default=os.environ.get('DJANGO_SUPERUSER_USERNAME', 'admin'))
        parser.add_argument('--password', default=os.environ.get('DJANGO_SUPERUSER_PASSWORD'))

    def handle(self, *args, **options):
        email, username, password = options['email'], options['username'], options['password']
        if not password:
            if not settings.DEBUG:
                raise CommandError('Set DJANGO_SUPERUSER_PASSWORD or pass --password.')
            password = 'admin'  # noqa: S105 (development only)

        if User.objects.filter(email=email).exists():
            self.stdout.write(self.style.WARNING(f'A user with the e-mail "{email}" already exists.'))
            return
        if User.objects.filter(username=username).exists():
            self.stdout.write(self.style.WARNING(f'A user with the username "{username}" already exists.'))
            return

        User.objects.create_superuser(
            email=email, username=username, password=password, first_name='Admin', last_name='User'
        )
        self.stdout.write(self.style.SUCCESS(f'Created the superuser "{username}" with the e-mail "{email}".'))
