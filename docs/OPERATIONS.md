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
