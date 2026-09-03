# Backend image.
#
# Multi-stage so the wheel build toolchain never ships to production. NumPy
# ships manylinux wheels for the supported Python versions, so this normally
# compiles nothing -- the builder stage exists so that a dependency without a
# wheel does not turn into a runtime failure.

FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build
COPY requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r requirements.txt


FROM python:3.12-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Run unprivileged. The app writes only to its SQLite file, which lives on a
# mounted volume owned by this user.
RUN useradd --create-home --uid 10001 raceintel
COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=raceintel:raceintel app ./app
COPY --chown=raceintel:raceintel scripts ./scripts

RUN mkdir -p /data && chown raceintel:raceintel /data
USER raceintel

ENV RI_DATABASE_URL="sqlite:////data/race_intelligence.db"

EXPOSE 8000

# The container is healthy only once the models are loaded and serving, not
# merely once the process exists -- start-period covers geometry integration.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status==200 else 1)"

# One worker. Simulation jobs live in an in-process registry, so a second
# worker would serve job ids it cannot see. Scaling out means moving the
# registry to Redis first -- see JobRegistry in app/simulation/jobs.py.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
