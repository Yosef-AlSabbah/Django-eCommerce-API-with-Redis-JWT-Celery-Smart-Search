## What and why

<!-- What does this change, and which problem does it solve? Link the issue: "Closes #123". -->

## How it was tested

<!-- The tests you added or changed, and anything you checked by hand. -->

## Checklist

- [ ] `ruff check .` and `ruff format --check .` pass
- [ ] `pytest` passes, and new behaviour has a test
- [ ] Existing `/api/v1/` responses still work for current clients, or the break is explained above
- [ ] New migrations only add to the schema, or the reason is explained above
- [ ] `CHANGELOG.md` has an entry under "Unreleased" if users will notice the change
- [ ] New settings are in `.env.example` and in the README
