# Operations notes

## Moving to a new major version of PostgreSQL

A new major version cannot open the files of an older one, so changing the image alone stops the database
from starting. Copy the data instead. With Docker Compose, from version 17 to 19 for example:

1. Stop everything that writes, and save the data. Check that `backup.sql` is complete and keep a copy.

   ```bash
   docker compose stop nginx web celery_worker celery_beat
   docker compose exec -T database sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > backup.sql
   docker compose down
   ```

2. In `docker-compose.yml`, change the image to `postgres:19-alpine`. Give the service a new volume, which
   also has to be listed under `volumes` at the end of the file. Since version 18 it belongs at
   `/var/lib/postgresql`: `database_19:/var/lib/postgresql`. The old volume stays as it is.
3. Load the data before the application starts, because the migrations need an empty or a complete database.

   ```bash
   docker compose up -d --wait database
   docker compose exec -T database sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" "$POSTGRES_DB"' < backup.sql
   docker compose up -d
   ```

## Collation version warnings after an operating system or image upgrade

PostgreSQL warns when the collation library under a database has changed. Rebuild the indexes that
depend on it, then record the new version:

```sql
REINDEX DATABASE "db";
ALTER DATABASE "db" REFRESH COLLATION VERSION;
```

## The `pg_trgm` extension

Product search uses `pg_trgm`. The migrations create it, which the owner of a PostgreSQL 13 or newer
database is allowed to do. If your database user is not the owner, ask an administrator to run
`CREATE EXTENSION pg_trgm;` before you migrate.

## Request limits behind proxies

Limits for visitors count requests per IP address. The application has to know how many proxies stand
in front of it, because a client can write anything into `X-Forwarded-For`.

- Docker Compose: `NUM_PROXIES` is 1, for the bundled nginx.
- A load balancer in front of that: set `NUM_PROXIES=2`.
- No proxy: 0, the default outside Docker Compose.

If the number is too low, all visitors share one limit. If it is too high, the limits can be avoided.
