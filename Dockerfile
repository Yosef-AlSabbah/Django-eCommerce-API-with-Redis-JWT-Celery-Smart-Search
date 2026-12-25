FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /code

# Every dependency has a binary wheel, so no compiler is needed. This layer is cached until the
# requirements change.
ARG REQUIREMENTS=requirements.txt
COPY requirements.txt requirements-dev.txt ./
RUN pip install -r ${REQUIREMENTS}

COPY . .

# Run as an unprivileged user that can write only to the static files and the uploads.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p staticfiles media \
    && chown app:app staticfiles media \
    && chmod +x entrypoint.sh
USER app

EXPOSE 8000

# ASGI server: it answers HTTP requests and the WebSocket routes.
CMD ["uvicorn", "ecommerce_api.asgi:application", "--host", "0.0.0.0", "--port", "8000"]
