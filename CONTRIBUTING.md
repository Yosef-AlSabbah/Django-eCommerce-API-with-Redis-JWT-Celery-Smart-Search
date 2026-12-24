# Contributing

Thank you for helping. Bug reports, documentation, tests and code are all welcome, and you do not need
to be an expert in this project to start.

## Before you start

- Read the [code of conduct](CODE_OF_CONDUCT.md).
- Search the [issues](https://github.com/Yosef-AlSabbah/Django-eCommerce-API-with-Redis-JWT-Celery-Smart-Search/issues)
  and the [roadmap](docs/ROADMAP.md). Somebody may already be working on it.
- For anything bigger than a small fix, open an issue first. Agreeing on the approach takes minutes;
  rewriting a finished pull request takes days.

| You want to | Do this |
| --- | --- |
| Report a bug | Open a [bug report](https://github.com/Yosef-AlSabbah/Django-eCommerce-API-with-Redis-JWT-Celery-Smart-Search/issues/new?template=bug_report.yml) |
| Report a security problem | [Report it privately](SECURITY.md), never in an issue |
| Suggest a feature | Open a [feature request](https://github.com/Yosef-AlSabbah/Django-eCommerce-API-with-Redis-JWT-Celery-Smart-Search/issues/new?template=feature_request.yml) |
| Ask a question | See [SUPPORT.md](SUPPORT.md) |
| Fix a typo or a small bug | Open a pull request directly |
| Build something bigger | Open an issue, agree on the approach, then open a pull request |

## Development setup

You need Python 3.12 or newer. The tests need nothing else: no database, no Redis and no `.env` file.

```bash
git clone https://github.com/<your-username>/Django-eCommerce-API-with-Redis-JWT-Celery-Smart-Search.git
cd Django-eCommerce-API-with-Redis-JWT-Celery-Smart-Search
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pre-commit install
pytest
```

To run the API itself, use Docker. The code reloads when you save a file:

```bash
cp .env.example .env
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
```

The API answers at <http://localhost:8000>. Create an administrator and sample products with:

```bash
docker compose exec web python manage.py create_superuser
docker compose exec web python manage.py populate_shop
```

## Checks to run before you push

```bash
ruff check .
ruff format --check .
python manage.py makemigrations --check --dry-run --settings=ecommerce_api.settings.test
pytest
```

If you changed the requirements, also look for known vulnerabilities. Please report findings as described
in [SECURITY.md](SECURITY.md) and not in a public issue:

```bash
pip-audit -r requirements.txt --disable-pip --no-deps
```

`pre-commit` runs the first two on every commit. CI runs all of them, and it needs no secrets, so it
works the same way in your fork.

## Testing

- New behaviour needs a test, and a bug fix needs a test that fails without the fix.
- The tests run on SQLite by default. Code that uses PostgreSQL features or row locks also has to be
  tested on PostgreSQL. CI does this for you; locally, point the tests at a server whose user may
  create databases. With the development stack running, that is:

  ```bash
  TEST_DATABASE_URL=postgres://user:password@localhost:5432/db pytest
  ```

- Never call a real service in a test. Patch the gateway or provider class.
- `pytest --cov` shows which lines are not covered.

## Rules of the code

- **Keep the API compatible.** Clients depend on `/api/v1/`. Adding a field is fine; renaming,
  removing or changing the type of one is not. If security makes a break unavoidable, describe it in
  the changelog.
- **Migrations only add.** Do not edit a migration that is already on `master`.
- **Check access on every object.** Filter by the current user in the query instead of comparing
  afterwards, and test with a second user.
- **Money and stock change in a transaction.** Lock the rows with `select_for_update()`, and use
  `Decimal`, never `float`.
- **Talk to other services with a timeout**, and never log keys, passwords, one-time codes or
  personal data.
- **Avoid a query per row.** Use `select_related` and `prefetch_related` in list endpoints.
- **Settings come from the environment.** Add new ones to `.env.example` and the README.
- **Dependencies:** edit `requirements.in` or `requirements-dev.in`, then run the `uv pip compile`
  command at the top of that file.
- Ruff decides the formatting. Comments explain why, not what.

## Pull requests

- Create a branch from `master` and keep it to one topic.
- Write commit subjects in the imperative: "Add wishlist endpoint", not "Added" or "Adds".
- Fill in the pull request template, and add a line to `CHANGELOG.md` if users will notice the change.
- A maintainer reviews it. Please answer in the pull request, and do not worry if changes are asked
  for: that is normal.

## Licence of your contribution

The project uses the [MIT licence](LICENSE). By contributing you agree that your contribution is
published under the same licence, and you confirm that you have the right to do so. You keep your
copyright. There is nothing to sign.
