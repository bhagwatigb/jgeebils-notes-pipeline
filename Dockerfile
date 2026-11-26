FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PUPPETEER_SKIP_CHROMIUM_DOWNLOAD=true \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium \
    CHROME_BIN=/usr/bin/chromium

RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium \
    nodejs \
    npm \
    fonts-liberation \
    fonts-dejavu-core \
    libxrender1 \
    libxext6 \
    libfreetype6 \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN npm init -y && npm install --no-save katex @mermaid-js/mermaid-cli

RUN printf '{"executablePath":"/usr/bin/chromium","args":["--no-sandbox","--disable-setuid-sandbox","--disable-dev-shm-usage"]}\n' > /app/puppeteer.json
ENV MERMAID_PUPPETEER_CONFIG=/app/puppeteer.json

COPY . .

CMD ["python3", "verify_v2_dp5.py"]
