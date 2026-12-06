FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN groupadd --gid 10001 radar \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /app radar

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .

COPY config.example.yaml ./

USER radar
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=2)"]

# Demo mode needs no config and makes no network probes. Override the command
# to run with a mounted real config; keep the host-side port on loopback.
CMD ["local-llm-radar", "--demo", "--host", "0.0.0.0"]
