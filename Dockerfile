FROM python:3.10-slim

WORKDIR /app

# Install curl for healthcheck validation
RUN apt-get update && \
    apt-get install -y curl && \
    rm -rf /var/lib/apt/lists/*

COPY server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy root components explicitly
COPY . .

# Explicit python resolution
ENV PYTHONPATH=/app
ENV ENABLE_WEB_INTERFACE=true

# OpenEnv Standard / huggingface Spaces Port Requirements
EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:7860/docs || exit 1

CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "7860"]
