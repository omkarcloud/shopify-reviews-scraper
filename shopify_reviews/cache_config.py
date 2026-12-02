"""Cache TTL per /shopify-reviews/* endpoint (cache.py, keyed on the
validated params). api.py caches inside: what a store runs is resolved
once and shared by its four endpoints, and one cached page of reviews
serves both the reviews endpoint and the summary that reads its header.
"""
from datetime import timedelta

# Which review app a store runs, its public ids and a product's id: a store changes its app rarely.
RESOLVE_CACHE = timedelta(hours=24)
# One page of a store's or product's reviews: a busy store gets new reviews within the hour.
REVIEWS_CACHE = timedelta(hours=1)
# Rating, count and histogram move with the same reviews, slowly in aggregate.
SUMMARY_CACHE = timedelta(hours=3)
# An app's App Store reviews: the leaders get a few an hour.
APP_REVIEWS_CACHE = timedelta(hours=1)
# An app's listing (pricing plans, description, rating) is edited by its developer now and then.
APP_DETAILS_CACHE = timedelta(hours=12)
# Search and category rankings reorder daily at most.
APP_SEARCH_CACHE = timedelta(hours=6)
CATEGORY_CACHE = timedelta(hours=6)
# A developer publishes a new app rarely.
DEVELOPER_CACHE = timedelta(hours=12)
# The search box's suggestions are a fixed vocabulary.
SUGGESTIONS_CACHE = timedelta(hours=24)
