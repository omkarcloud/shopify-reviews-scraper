"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from shopify_reviews import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # a product link on any Shopify store: its reviews with rating, title, text, photos, reviewer, verified badge and
    # the store's reply, from whichever review app the store runs (Judge.me, Okendo, Yotpo, Stamped or Loox)
    save("products_reviews.json", run(schemas.ProductReviewsSchema, api.products_reviews, product='https://www.rhodeskin.com/products/peptide-lip-treatment'))

    # the product's average rating, review count, star histogram, review topics and reviewer demographics
    save("products_summary.json", run(schemas.ProductSchema, api.products_summary, product='https://www.rhodeskin.com/products/peptide-lip-treatment'))

    # every review of a store, each with the product it is for
    save("stores_reviews.json", run(schemas.StoreReviewsSchema, api.stores_reviews, store='rhodeskin.com'))
