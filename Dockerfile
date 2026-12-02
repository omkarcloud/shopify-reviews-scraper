FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1

COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt

RUN mkdir app
WORKDIR /app
COPY . /app

EXPOSE 8000

# No browser needed: the scraper reads each store's product page and its review app's own API
# (Judge.me, Okendo, Yotpo, Stamped, Loox), and the Shopify App Store, over plain HTTP.
CMD ["python", "run.py"]
