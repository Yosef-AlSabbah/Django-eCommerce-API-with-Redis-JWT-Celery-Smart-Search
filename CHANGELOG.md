# Changelog

All notable changes to this project are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Security

- The product chat history (`GET /api/v1/chat/<product_id>/`) returns only the messages that the
  requesting user sent or received. Reported and fixed by Peter Wilfahrt
  ([@p-w](https://github.com/p-w), [pw.is](https://pw.is)).
- Live chat messages are delivered only to their sender and their recipient, and a seller can write
  only to people who contacted them about the product or ordered it.
- Shipping costs can be calculated only by the customer of an order or by staff, and only before a
  payment was started.
- Payments are compared with the total of the order, and a repeated or simultaneous confirmation of a
  payment has no effect.
- Keys of payment and shipping providers, and customer addresses, are no longer written to the log.

### Added

- A new README, contributing guide, code of conduct, security policy, support page, and templates for
  issues and pull requests.
- `docker-compose.dev.yml` with automatic reload and development tools.
- `/health/live/` for container health checks.
- Settings for integrations that the code read but no setting provided: `ZIBAL_MERCHANT_ID`,
  `SMS_IR_API_KEY`, `SMS_IR_LINE_NUMBER` and `POSTEX_API_KEY`.
- CI runs the linter, the tests on SQLite and PostgreSQL, and the documented Docker Compose start.
- `/api/v1/addresses/` to manage delivery addresses. Orders need one, and there was no way to create it.
- `DELETE /api/v1/coupon/apply-coupon/` removes the coupon from the cart.
- Every attempt to pay is stored. Payments that arrive but do not fit their order are marked
  "Needs review" in the admin site.
- `TAX_RATE`, `SHIPPING_FLAT_RATE` and `DEFAULT_PRODUCT_WEIGHT` settings.
- Items of an order also contain `product_id`, `product_name` and `unit_price`.

### Fixed

- `docker compose up` works from a clean clone. Packages that the stack ran were not installed, and
  the database container had no credentials.
- WebSocket routes work in the Docker setup, which now serves the project over ASGI.
- `GET /api/v1/cart/` no longer fails when the cart has products in it, or when one of them was
  deleted.
- Clearing the cart, or ordering, also removes the coupon.
- A coupon applied to the cart is used by the order. Before, it had to be sent again as `coupon_code`.
- Product search works on a new PostgreSQL database: a migration creates the `pg_trgm` extension.
  Search also covers product descriptions, as it already did on SQLite.
- The order confirmation e-mail is sent.
- The product feed at `/feed/` works.
- Sellers receive live messages from buyers. Before, a seller's connection never joined the rooms of
  their buyers.
- Chat messages are saved before they are delivered, so a message that could not be saved is no
  longer shown to the other side.
- Malformed chat payloads get an error message instead of closing the connection.
- Stock is taken once per order. Before, it was taken when the order was created and again when it was
  paid.
- Stock and coupon limits hold when several people order at the same moment.
- Orders keep the names, prices and address they were made with. Before, editing a product changed old
  orders, and deleting it removed the items from them.
- A payment that cannot be checked because the gateway is unreachable stays open instead of being marked
  as failed.
- Postex shipments and quotes work. They used product fields that no longer exist; the weight now comes
  from the "Weight" attribute of a product.
- A new shipping cost also updates the total of the order.
- Staff can change the status of an order. Before, the change was accepted and ignored.
- `PATCH /api/v1/coupon/<id>/` works without sending all fields.

### Changed

- **Deployment:** `DEBUG` in the environment now selects the settings: `True` for development,
  anything else for production. Before, development settings with `DEBUG=True` were always active.
  Production settings need `ALLOWED_HOSTS`, a real `SECRET_KEY`, and HTTPS (or `USE_HTTPS=False`).
  See `.env.example`.
- **Deployment:** PostgreSQL and Redis are no longer published on the host. Flower is optional
  (`--profile monitoring`), local only, and takes `FLOWER_BASIC_AUTH`.
- The cart shows current prices. Before, a price was fixed when the product was added.
- `create_superuser` asks for a password outside development, and `populate_shop` no longer creates
  an administrator or downloads pictures.
- Calls to payment, shipping and SMS services time out after 10 seconds.
- Dependencies are updated and split into runtime (`requirements.txt`) and development
  (`requirements-dev.txt`).
- Live chat events also contain `recipient` and `message_id`.
- Continuous integration runs without repository secrets, so it also works for pull requests from
  forks.
- `GET /payment/verify/` answers with status 503 when the gateway cannot be reached. It used to be 400.
- `POST /shipping/calculate-cost/` needs a signed-in user.
- Staff can no longer write calculated amounts of an order (`subtotal`, `discount_amount`,
  `total_payable`) or its currency.

### Removed

- Files that were not part of the project: the collected `staticfiles/`, `create_dirs.py`,
  `refresh_collation.sql`, `wait-for-it.sh`, `WhatIsNEW` and `CODE_REVIEW_REPORT.md`. The useful parts
  moved to `docs/`.
