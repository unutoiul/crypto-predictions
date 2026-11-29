FROM python:3.12-slim

# LightGBM needs the OpenMP runtime.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# This image is meant for a public server: it will not start without APP_PASSWORD.
# Mount a persistent volume at /var/data.
ENV REQUIRE_AUTH=1 \
    PYTHONUNBUFFERED=1 \
    CC_DATA_DIR=/var/data/data \
    CC_REPORTS_DIR=/var/data/reports

CMD ["python", "main.py"]
