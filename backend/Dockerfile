# Twiggy backend image (D19). Runs on any Docker host; the port comes from $PORT (Render sets it), default 8000.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FORWARDED_ALLOW_IPS=*

RUN useradd -m -u 1000 user
WORKDIR /home/user/app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=user . .
USER user

EXPOSE 8000
# One worker on purpose: the free tier has little RAM, and the rate limiter lives in memory.
# FORWARDED_ALLOW_IPS (above) lets uvicorn trust the host's proxy headers, so client IPs reach the rate limiter.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
