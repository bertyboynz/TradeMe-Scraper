FROM mcr.microsoft.com/playwright/python:v1.45.0-jammy

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY trademe_scraper.py .

# The -u flag ensures Python outputs strings straight to Unraid logs immediately without buffering
CMD ["python", "-u", "trademe_scraper.py"]