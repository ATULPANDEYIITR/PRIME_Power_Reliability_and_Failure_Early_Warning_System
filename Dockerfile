FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PRIME_HOST=0.0.0.0 \
    PRIME_PORT=8000 \
    PRIME_RELOAD=false \
    PRIME_DATABASE_PATH=/app/data/prime.db \\
    PRIME_WEB_ROOT=/app/web

WORKDIR /app
COPY pyproject.toml README.md requirements.txt ./
COPY src ./src
COPY web ./web
COPY main.py ./main.py
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir . \
    && groupadd --system app && useradd --system --gid app --home-dir /app app \
    && mkdir -p /app/data && chown -R app:app /app

USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3)" || exit 1

CMD ["python", "main.py"]
