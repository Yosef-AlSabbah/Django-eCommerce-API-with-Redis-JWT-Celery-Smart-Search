# Django eCommerce API

[![CI](https://github.com/Yosef-AlSabbah/Django-eCommerce-API-with-Redis-JWT-Celery-Smart-Search/actions/workflows/django.yml/badge.svg?branch=master)](https://github.com/Yosef-AlSabbah/Django-eCommerce-API-with-Redis-JWT-Celery-Smart-Search/actions/workflows/django.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Python 3.12 to 3.15](https://img.shields.io/badge/python-3.12%20to%203.15-blue.svg)
![Django 6.0](https://img.shields.io/badge/django-6.0-0C4B33.svg)

The backend of an online marketplace, as a REST API. People register, sell products, fill a cart,
order, pay and talk to sellers. You bring the storefront: web, mobile or both.

It is built with Django REST Framework, PostgreSQL, Redis, Celery and Channels, runs with one Docker
command, and needs no paid service to try out.

**[Quick start](#quick-start)** ·
[Features](#features) ·
[API](#api-overview) ·
[Configuration](#configuration) ·
[Architecture](#architecture) ·
[Testing](#testing) ·
[Deployment](#deployment) ·
[Contributing](#contributing)

## Features

**Catalogue**

- Products with categories, tags, pictures and free-form attributes (text, numbers, lists)
- Every user can sell; owners and staff manage a product
- Filtering, ordering and full-text search. On PostgreSQL the search knows word forms, ranks the results
  and tolerates typing mistakes
- Recommendations from what people bought together, and a wishlist
- Reviews and ratings, only from people who bought the product
- Search suggestions while typing, over a WebSocket
- RSS feed and sitemap

**Buying**

- Cart for guests and signed-in users
- Percentage coupons with a validity period, usage limit and minimum purchase
- Orders with stock checks, discount, tax and shipping cost, safe to repeat after a lost connection
- Status history, cancellation and refund records. Unpaid orders can expire, and sellers hear about low stock
- Payments with [Zibal](https://zibal.ir) and shipments with [Postex](https://postex.ir). You can add
  other providers, and stand-ins let you try everything locally

**Accounts and messages**

- Registration with e-mail activation, password reset, JWT with refresh and logout
- Sign-in with a one-time code by SMS ([SMS.ir](https://sms.ir)), or a browser session with Google
- Live chat between a buyer and the seller of a product

**For developers**

- Interactive documentation generated from the code (OpenAPI 3)
- One response format for results, errors and pagination
- Sales reports for staff, health checks for load balancers, and demo data
- Request throttling, background tasks, scheduled tasks and an admin site

## Quick start

You need [Docker](https://docs.docker.com/get-docker/) with Compose.

```bash
git clone https://github.com/Yosef-AlSabbah/Django-eCommerce-API-with-Redis-JWT-Celery-Smart-Search.git
cd Django-eCommerce-API-with-Redis-JWT-Celery-Smart-Search
cp .env.example .env
docker compose up -d --build --wait
```

Add sample products with orders and reviews, and an administrator (`admin@admin.com`, password `admin`):

```bash
docker compose exec web python manage.py populate_shop
docker compose exec web python manage.py create_superuser
```

| Open | Address |
| --- | --- |
| API | <http://localhost/api/v1/products/> |
| Interactive documentation | <http://localhost/api/schema/swagger-ui/> |
| Admin site | <http://localhost/admin/> |

Port 80 is taken? Set `HTTP_PORT=8080` in `.env`. E-mails are printed to the log:
`docker compose logs web celery_worker`. Stop everything with `docker compose down`; add `-v` to also
delete the data.

## API overview

The [interactive documentation](http://localhost/api/schema/swagger-ui/) of your installation lists
every endpoint and field. The main ones are:

| Area | Endpoints |
| --- | --- |
| Accounts | `/auth/register/`, `/auth/activate/`, `/auth/me/`, `/auth/set-password/`, `/auth/reset-password/` |
| Tokens | `/auth/token/create/`, `/auth/token/refresh/`, `/auth/token/verify/`, `/auth/token/destroy/` |
| One-time codes | `/auth/request-otp/`, `/auth/verify-otp/`, `/auth/confirm-phone/` |
| Products | `/api/v1/products/`, `/api/v1/products/<slug>/`, `/api/v1/products/user-products/` |
| Reviews | `/api/v1/products/<slug>/reviews/` |
| Recommendations | `/api/v1/products/recommendations/` |
| Wishlist | `/api/v1/wishlist/`, `/api/v1/wishlist/<product_id>/` |
| Categories | `/api/v1/categories/` |
| Cart | `/api/v1/cart/`, `/api/v1/cart/add/<id>/`, `/api/v1/cart/remove/<id>/`, `/api/v1/cart/clear/` |
| Coupons | `/api/v1/coupon/`, `/api/v1/coupon/apply-coupon/` |
| Addresses | `/api/v1/addresses/` |
| Orders | `/api/v1/orders/`, `/api/v1/orders/<id>/cancel/`, `/api/v1/orders/<id>/refund/` |
| Sales report (staff) | `/api/v1/reports/sales/?start=2025-01-01&period=month` |
| Health | `/health/live/`, `/health/ready/` |
| Payments | `/payment/process/<order_id>/`, `/payment/verify/` |
| Shipping | `/shipping/cities/`, `/shipping/calculate-cost/` |
| Chat | `/api/v1/chat/<product_id>/` |
| WebSockets | `/ws/chat/room/<product_id>/`, `/ws/search/` |

### Examples

Search the catalogue, cheapest first:

```bash
curl "http://localhost/api/v1/products/?search=yoga&price__lt=100&ordering=price"
```

```json
{
  "success": true,
  "message": "Success",
  "data": [
    {
      "product_id": "0b0f6a3e-6f0c-4c51-9d3b-3a4a0e6f8c11",
      "name": "Yoga Mat",
      "price": "49.99",
      "stock": 120,
      "rating": {"average": 0.0, "count": 0}
    }
  ],
  "meta": {"pagination": {"count": 1, "current_page": 1, "total_pages": 1, "page_size": 10}}
}
```

(Shortened. A product has more fields.)

Get a token, then use it:

```bash
curl http://localhost/auth/token/create/ \
  -H "Content-Type: application/json" \
  -d '{"email": "admin@admin.com", "password": "admin"}'

curl http://localhost/auth/me/ -H "Authorization: Bearer <access token>"
```

Put a product in the cart. The cart belongs to the session, so keep the cookies:

```bash
curl -c cookies.txt -b cookies.txt http://localhost/api/v1/cart/add/<product_id>/ \
  -H "Content-Type: application/json" -d '{"quantity": 2}'

curl -c cookies.txt -b cookies.txt http://localhost/api/v1/cart/
```

Order what is in the cart. An order needs a delivery address:

```bash
curl http://localhost/api/v1/addresses/ -H "Authorization: Bearer <access token>" \
  -H "Content-Type: application/json" \
  -d '{"province": "Gaza", "city": "Gaza", "postal_code": "970", "full_address": "1 Sea Street",
       "receiver_name": "Sara", "receiver_phone": "+970599000001"}'

curl -c cookies.txt -b cookies.txt http://localhost/api/v1/orders/ \
  -H "Authorization: Bearer <access token>" \
  -H "Idempotency-Key: $(uuidgen)" \
  -H "Content-Type: application/json" -d '{"address_id": 1}'
```

If the answer gets lost, send the request again with the same key. You get the same order, not a second one.

Chat over a WebSocket, signed in with the same token:

```js
const socket = new WebSocket('ws://localhost/ws/chat/room/<product_id>/', ['bearer', accessToken]);
socket.onmessage = (event) => console.log(JSON.parse(event.data));
socket.onopen = () => socket.send(JSON.stringify({ message: 'Is this still available?' }));
```

Errors have the same shape everywhere, with details in `errors` when a field is wrong:

```json
{"success": false, "message": "Validation failed", "errors": {"password": ["This field is required."]}}
```

## Configuration

Everything is set with environment variables, or in `.env`. [`.env.example`](.env.example) describes
all of them. The ones that matter first:

| Variable | Purpose |
| --- | --- |
| `DEBUG` | `True` selects the development settings, anything else the production settings |
| `SECRET_KEY` | Signs sessions and tokens. Must be your own value in production |
| `ALLOWED_HOSTS` | Host names the site answers to |
| `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` | Origins of your browser clients |
| `DATABASE_URL`, `REDIS_URL`, `CELERY_BROKER_URL` | Connections to PostgreSQL and Redis |
| `JWT_ACCESS_MINUTES`, `JWT_REFRESH_DAYS` | Lifetime of tokens |
| `THROTTLE_ANON`, `THROTTLE_USER`, `NUM_PROXIES` | Request limits, and how clients are recognised behind proxies |
| `EMAIL_URL`, `DEFAULT_FROM_EMAIL` | How e-mail is sent, and from whom |
| `USE_HTTPS`, `BEHIND_PROXY` | HTTPS behaviour in production |
| `TAX_RATE`, `SHIPPING_FLAT_RATE` | Tax as a fraction of the subtotal, and shipping cost without a quote |
| `UNPAID_ORDER_HOURS`, `MAX_UNPAID_ORDERS`, `LOW_STOCK_THRESHOLD` | When unpaid orders are canceled, how many a customer can have, and when sellers are warned |
| `ZIBAL_MERCHANT_ID` | Payments with Zibal |
| `POSTEX_API_KEY` | Shipments with Postex |
| `SMS_IR_API_KEY`, `SMS_IR_OTP_TEMPLATE_ID` | One-time codes with SMS.ir. In development they are printed to the log without a key |
| `GOOGLE_OAUTH2_KEY`, `GOOGLE_OAUTH2_SECRET` | Sign-in with Google |

The integrations are optional. In development, stand-ins take their place, so you can try a complete
order without an account anywhere: `/payment/process/<order_id>/` answers with the address of a test page
where you accept or decline the payment.

To add a provider, write a subclass of `PaymentGateway` or `ShippingProvider` and list it in
`PAYMENT_GATEWAYS` or `SHIPPING_PROVIDERS` in the settings.

## Architecture

```mermaid
flowchart LR
    client[Web or mobile client] --> nginx
    nginx -->|HTTP and WebSocket| web[Django, ASGI]
    nginx --> files[(Static files and uploads)]
    web --> db[(PostgreSQL)]
    web --> redis[(Redis)]
    redis --> worker[Celery worker]
    beat[Celery beat] --> redis
    worker --> db
    web --> services[Zibal, Postex, SMS.ir]
    worker --> services
```

Redis is the cache, the session store, the channel layer of the WebSockets and the queue of the
background tasks.

| Folder | Responsibility |
| --- | --- |
| `account` | Users, profiles, addresses, authentication |
| `shop` | Products, categories, reviews, search, recommendations |
| `cart`, `coupons` | Cart in the session, discounts |
| `orders` | Orders and their items |
| `payment`, `shipping`, `sms` | Integrations with outside services |
| `chat` | Messages between buyers and sellers |
| `ecommerce_api` | Settings, URLs, response format, shared code |

## Testing

The tests need no running services:

```bash
pip install -r requirements-dev.txt
pytest
```

They use SQLite by default. Set `TEST_DATABASE_URL` to run them on PostgreSQL, which also covers its
search features. CI runs both. [CONTRIBUTING.md](CONTRIBUTING.md) has the full development setup.

## Deployment

The Compose file is a good start for a single server. Before you open it to the public:

1. Set `DEBUG=False`, a new `SECRET_KEY`, your `ALLOWED_HOSTS`, and a strong database password (in
   `POSTGRES_PASSWORD` and `DATABASE_URL`).
2. Terminate HTTPS in front of the application. The bundled nginx speaks plain HTTP, so put a load
   balancer or a proxy with certificates before it, or add certificates to `nginx/nginx.conf`. The
   component that receives HTTPS must send `X-Forwarded-Proto: https` to Django; then set
   `BEHIND_PROXY=True`.
3. Configure a real mail server in `EMAIL_URL`.
4. Back up the `database` and `media_volume` volumes.
5. Check your settings: `docker compose exec web python manage.py check --deploy`.

`/health/live/` answers while the process is running. Flower, the task monitor, starts with
`docker compose --profile monitoring up -d` on <http://localhost:5555>. It listens on the server itself
only; set `FLOWER_BASIC_AUTH` as well. More in the [operations notes](docs/OPERATIONS.md).

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md) for ideas, and [CHANGELOG.md](CHANGELOG.md) for what changed.

## Contributing

Contributions are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) explains the setup, the checks and the
rules, and issues labelled
[good first issue](https://github.com/Yosef-AlSabbah/Django-eCommerce-API-with-Redis-JWT-Celery-Smart-Search/labels/good%20first%20issue)
are a good place to start. Please follow the [code of conduct](CODE_OF_CONDUCT.md), and report security
problems [privately](SECURITY.md).

Thank you to the people who have contributed:

- [Yousef M. Y. AlSabbah](https://github.com/Yosef-AlSabbah), author and maintainer
- [Amirhossein Moloki](https://github.com/amirhossein-moloki): payment, shipping and SMS integrations,
  product attributes, Docker setup and tests
- [Peter Wilfahrt](https://github.com/p-w): security of the product chat

## Licence

[MIT](LICENSE) © 2025 Yousef M. Y. AlSabbah
