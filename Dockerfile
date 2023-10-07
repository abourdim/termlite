FROM python:3.12-slim

LABEL maintainer="TermLite" \
      description="Self-hosted remote access hub"

RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client openssl bash curl && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV TERMLITE_DATA=/data
ENV TERMLITE_HOST=0.0.0.0
ENV TERMLITE_PORT=8443

VOLUME ["/data"]
EXPOSE 8443 2222

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -f http://localhost:8443/health || exit 1

CMD ["python", "-m", "uvicorn", "backend.main:app", \
     "--host", "0.0.0.0", "--port", "8443", \
     "--log-level", "info"]
