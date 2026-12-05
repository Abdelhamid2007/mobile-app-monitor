"""Business logic tests of a client's shop or app: concurrency, idempotency, authorization,
outage of the payment provider, data integrity, session isolation and order state transitions.

A *profile* describes the shop: its address, its environment (staging or production), the test
accounts and the HTTP calls that log in, add to cart, check out, read an order... Ready made
profiles exist for WooCommerce, Shopify and YouCan (templates.py); a custom profile describes any
other shop or app. engine.py runs the seven tests against a profile, policy.py decides which of
them may run (production, consent of the client), load.py drives load tests with k6.
"""
