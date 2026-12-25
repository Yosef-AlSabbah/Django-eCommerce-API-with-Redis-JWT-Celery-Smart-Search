# Changelog

All notable changes to this project are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Security

- `/auth/me/` needs `current_password` to change the password, like `/auth/set-password/`. Clients that change
  the password there have to send it. Accounts without a password can still set one.

## [2.0.0] - 2026-12-25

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
- One-time codes allow five wrong guesses, a new code replaces the earlier ones, and codes can be
  requested once a minute and five times an hour for a number. Inactive accounts cannot use them.
- Attempts to sign in, registrations and e-mails to users have their own request limits. Clients are
  recognised by an address that they cannot choose themselves.
- A new password ends all sessions of the user, and passwords set through `/auth/me/` follow the
  password rules.
- One-time codes and phone numbers are no longer written to the log.
- Only superusers can give rights to users or change other superusers in the admin site.
- WebSocket connections from unknown sites are refused.
- Updated dependencies, several of which had known vulnerabilities.
- CI scans the code with CodeQL, reviews new dependencies, and checks all of them with pip-audit.
- A phone number can be used to sign in only after its owner confirmed it with a code. Accounts that were
  created with a code are confirmed. Other users with a phone number confirm it once with
  `POST /auth/confirm-phone/` while they are signed in. If they sign in with a code before that, they get a
  new account.
- Limits for one-time codes also hold for different spellings of a number and for parallel requests, and there
  is a limit per day.
- Customers can have 10 unpaid orders at a time (`MAX_UNPAID_ORDERS`).
- Reviews need an order that was paid.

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
- WebSockets accept access tokens, as a subprotocol or in the `Authorization` header.
- `SMS_PROVIDER` selects how text messages are sent. In development they are printed to the log unless
  `SMS_IR_API_KEY` is set.
- `JWT_ACCESS_MINUTES`, `JWT_REFRESH_DAYS`, `THROTTLE_ANON`, `THROTTLE_USER`, `THROTTLE_LOGIN` and
  `NUM_PROXIES` settings.
- Filters `category` and `tag` for products. The API documentation already listed them.
- Attributes and reviews in the admin site.
- `POST /api/v1/orders/<id>/cancel/`. Customers can cancel until their order is prepared for shipping, and
  staff at any time. The items go back into the stock and the coupon can be used again.
- `POST /api/v1/orders/<id>/refund/` for staff, to record full or partial refunds. No money is transferred.
- Orders contain a `history` of their status.
- `UNPAID_ORDER_HOURS` cancels unpaid orders after some time. The default is 24, and 0 turns it off.
  Orders from before this version and orders that staff made by hand are not canceled.
- An `Idempotency-Key` header for new orders. A repeated request returns the first order.
- E-mails to customers when an order is shipped or canceled, and to sellers when a product is running out
  (`LOW_STOCK_THRESHOLD`).
- `PAYMENT_GATEWAY` and `SHIPPING_PROVIDER` choose the providers for new orders, and `PAYMENT_GATEWAYS` and
  `SHIPPING_PROVIDERS` list the ones that exist. Projects can add their own.
- Stand-ins for both in development, so that a complete order can be tried without any account. The
  production settings refuse them.
- `/api/v1/wishlist/`.
- `GET /api/v1/products/recommendations/`, based on earlier orders, the wishlist and the cart, and filled up
  with popular products.
- `GET /api/v1/reports/sales/` for staff: revenue, orders, refunds and best sellers of a period.
- `/health/ready/` tells whether the database and Redis can be reached.
- `populate_shop` also creates past orders and reviews. `--no-orders` leaves them out.
- `POST /auth/confirm-phone/`, and `phone_verified` in `/auth/me/`.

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
- Signing in with a one-time code creates an account for a new phone number. It ended in an error.
- The link in the activation e-mail uses `DOMAIN`. It always pointed to `127.0.0.1:8000`.
- A phone number that is already in use gives a validation error instead of a server error, and any
  number of users can leave it empty.
- Accounts and products that have chat messages can be deleted. The messages are deleted with them.
- Malformed search requests over the WebSocket get an answer instead of closing the connection.
- Error responses keep their `Retry-After` and `WWW-Authenticate` headers.
- A page of the chat history that does not exist gives 404 instead of 500.
- Sold-out products can be opened, and their owner can restock them. Both gave 404. Lists still leave
  them out.
- Changes of products and categories, and new reviews, are visible at once. They could be up to a week
  late, and every page of the category list showed the first one.
- `ordering` works together with `search`.
- Customers can review a product after the order was sent, not only while it is marked as paid. A second
  review gives a clear error instead of a server error.
- Recommendations work. They now come from the orders in the database: products bought together come
  first, then others with the same category or tags. Sold-out products are left out.
- Filtering by part of a tag no longer lists a product more than once.
- Long product names and category names that already exist no longer end in a server error.
- Lists of products need the same few database queries for any number of products.
- If an order is canceled while its shipment is created, the shipment is canceled too, or staff see a note in
  the history of the order.
- The API description contains no errors, and names all operations of the cart.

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
- **Access tokens are valid for one hour instead of 15 days.** They cannot be revoked, and they outlived
  their refresh tokens. Clients have to use `/auth/token/refresh/`, or set `JWT_ACCESS_MINUTES`.
- **Everybody has to sign in again after the upgrade**, because older tokens are not tied to a password.
- **Set `NUM_PROXIES` if you run your own proxy** in front of the application. See `docs/OPERATIONS.md`.
- Browser clients that use the WebSockets have to be listed in `CORS_ALLOWED_ORIGINS`, unless they are
  served from one of the `ALLOWED_HOSTS`.
- The cart no longer sends its session key in an `X-Session-ID` header. The cookie contains it.
- Staff need the permissions of Django to change users in the admin site.
- Responses with status 204 and 205 have no body.
- Pages of single products no longer send a `Cache-Control` header that made browsers keep them for an hour.
- A canceled order cannot be opened again, because its stock may already be sold.
- Orders with received payments cannot be deleted, and orders can no longer be deleted in the admin site.
  Cancel them instead.
- `payment_status` can also be "Refunded".
- Search on PostgreSQL uses full-text search with indexes. It knows word forms, ranks matches in the name
  first, and shows names that are only similar when nothing else matches. Before, every product with a
  slightly similar name was in the results.
- `/feed/` lists the products that sold most in the last week.
- Django 6.0, Django REST framework 3.18 and new versions of all other dependencies. The Docker image uses
  Python 3.15, and CI tests Python 3.12 to 3.15. Django 6.0 needs Python 3.12 or newer.
- Docker Compose uses Redis 8.12 and nginx 1.30. PostgreSQL stays at 17, because a newer major version
  cannot open an existing database without a migration.

### Removed

- Files that were not part of the project: the collected `staticfiles/`, `create_dirs.py`,
  `refresh_collation.sql`, `wait-for-it.sh`, `WhatIsNEW` and `CODE_REVIEW_REPORT.md`. The useful parts
  moved to `docs/`.
