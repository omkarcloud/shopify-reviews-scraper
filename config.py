"""Configuration for the Shopify Reviews Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT                    port the API listens on (default 8000)
    SHOPIFY_REVIEWS_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                            (default: none, requests go out from your own connection).
                            Shopify stores, their review apps (Judge.me, Okendo, Yotpo,
                            Stamped, Loox) and the Shopify App Store answer home, office
                            and cloud connections alike, so you very likely don't need
                            this. Set a datacenter proxy here only if your server's
                            address is ever refused.
    CACHE                   0 fetches anew on every call (default 1: an answer is kept in memory for
                            a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

SHOPIFY_REVIEWS_PROXY = os.environ.get("SHOPIFY_REVIEWS_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
MAX_RETRIES = 3
RETRY_BACKOFF = 2
SHOPIFY_REVIEWS_COLD_PAGES = 5
SHOPIFY_REVIEWS_EXIT = SHOPIFY_REVIEWS_PROXY      # the exit every session leaves through: your proxy, or direct
SHOPIFY_REVIEWS_SUPPORT_EMAIL = False
