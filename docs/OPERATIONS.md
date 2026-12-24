# Operations notes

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
