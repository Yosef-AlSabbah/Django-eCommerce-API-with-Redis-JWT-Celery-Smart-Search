#!/bin/sh
# Prepare the database and the static files, then run the command of the container.
set -e

echo "Applying database migrations..."
python manage.py migrate --noinput

echo "Collecting static files..."
python manage.py collectstatic --noinput

exec "$@"
