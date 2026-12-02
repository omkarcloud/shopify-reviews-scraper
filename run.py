"""Start the Shopify Reviews Scraper API.

    python run.py            # http://localhost:8000
    PORT=9000 python run.py  # another port

Then:  curl "http://localhost:8000/products/reviews?product=https%3A%2F%2Fwww.rhodeskin.com%2Fproducts%2Fpeptide-lip-treatment"
"""
import bottle
from cheroot import wsgi

import config
import routes  # noqa: F401  (mounts the routes on bottle's default app)


def main():
    app = bottle.default_app()
    print(f"Shopify Reviews Scraper listening on http://localhost:{config.PORT}/")
    print(f"Try:  curl \"http://localhost:{config.PORT}/products/reviews?product=https%3A%2F%2Fwww.rhodeskin.com%2Fproducts%2Fpeptide-lip-treatment\"")
    server = wsgi.Server(("0.0.0.0", config.PORT), app, server_name="shopify-reviews-scraper", numthreads=16)
    try:
        server.start()
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()
