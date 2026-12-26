# Twiggy backend for a Hugging Face Docker Space (D19). HF expects port 7860 and a non-root user with uid 1000.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MCP_INTERNAL_URL=http://127.0.0.1:7860/mcp

RUN useradd -m -u 1000 user
WORKDIR /home/user/app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=user . .
USER user

EXPOSE 7860
# One worker on purpose: the free tier has little RAM, and the rate limiter lives in memory.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860", "--proxy-headers", "--forwarded-allow-ips", "*"]
