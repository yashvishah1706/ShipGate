FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY shipgate ./shipgate
COPY static ./static
COPY data/demo ./data/demo
COPY data/real ./data/real
# The signed threshold register. The service refuses to start without it.
COPY data/policy_register.json ./data/policy_register.json
COPY results ./results
COPY presentation ./presentation

# The attestation log is append-only. On a host with an ephemeral filesystem it
# resets on redeploy, which is fine for a demo and must not be claimed otherwise.
ENV SHIPGATE_LOG=/app/data/attestation.jsonl

EXPOSE 8000
CMD ["sh", "-c", "uvicorn shipgate.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
