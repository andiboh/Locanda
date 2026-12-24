# The portrait shops alone (app/shops.py), for a server online. The Locanda does not use it.
FROM python:3.13-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
# Before the code: a change to the code does not install everything again.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# One process only, on purpose: the shops write one request at a time inside it.
# Only the proxy of the service can reach this port, so its headers can be trusted.
CMD ["uvicorn", "app.shops:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips", "*"]
