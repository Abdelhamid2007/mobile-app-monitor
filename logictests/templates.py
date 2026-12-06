"""Ready made profiles: WooCommerce, Shopify, YouCan, a custom one to fill in, and the
demonstration shop (demo_shop.py). A template is a starting point: the client fills in the address,
the test product, the test accounts and the secrets, then adjusts what its shop does differently.

Secrets (${NAME}) are entered once in the web app and never shown again."""
import copy
import json
import re

from . import policy

ACCOUNTS = {
    "A": {"email": "test-a@exemple.ma", "password": "${LOGIC_A_PASSWORD}", "name": "Test Alami", "first_name": "Test", "last_name": "Alami",
          "phone": "+212600000001", "address": "1 rue de test", "city": "Casablanca", "postcode": "20000", "marker": ""},
    "B": {"email": "test-b@exemple.ma", "password": "${LOGIC_B_PASSWORD}", "name": "Test Bennani", "first_name": "Test", "last_name": "Bennani",
          "phone": "+212600000002", "address": "2 rue de test", "city": "Rabat", "postcode": "10000", "marker": ""},
    "C": {"email": "test-c@exemple.ma", "password": "${LOGIC_C_PASSWORD}", "name": "Test Chraibi", "first_name": "Test", "last_name": "Chraibi",
          "phone": "+212600000003", "address": "3 rue de test", "city": "Marrakech", "postcode": "40000", "marker": ""},
}
PSP_DOMAINS = ["*.cmi.co.ma", "*.payzone.ma", "*.stripe.com", "*.paypal.com", "*.youcanpay.com"]
FAULT = {"block": PSP_DOMAINS, "expect_message": r"(paiement|payment).{0,80}(indisponible|échou|impossible|unavailable|failed|réessa)",
         "clean_statuses": ["pending", "failed", "cancelled", "canceled", "on-hold"]}

WC_ADMIN = {"type": "basic", "user": "${WC_CONSUMER_KEY}", "password": "${WC_CONSUMER_SECRET}"}
WC_BILLING = {"first_name": "{account.first_name}", "last_name": "{account.last_name}", "address_1": "{account.address}",
              "city": "{account.city}", "postcode": "{account.postcode}", "country": "MA", "email": "{account.email}",
              "phone": "{account.phone}"}

WOOCOMMERCE = {
    "platform": "woocommerce",
    "base_url": "https://staging.ma-boutique.ma",
    "environment": "staging",
    "product": {"id": 123},
    "vars": {"payment_method": "cod"},
    "accounts": ACCOUNTS,
    "money": {"minor_units": False},
    "actions": {
        "login": {"method": "POST", "path": "/wp-login.php", "ok": [200],
                  "form": {"log": "{account.email}", "pwd": "{account.password}", "wp-submit": "Log In", "redirect_to": "/my-account/"}},
        "get_cart": {"path": "/wp-json/wc/store/v1/cart", "extract": {"nonce": "header:Nonce"}},
        "cart": {"path": "/wp-json/wc/store/v1/cart", "extract": {"cart_qty": "json:items_count"}},
        "add_to_cart": {"method": "POST", "path": "/wp-json/wc/store/v1/cart/add-item", "before": ["get_cart"],
                        "headers": {"Nonce": "{nonce}"}, "json": {"id": "{product.id}", "quantity": "{qty}"}},
        "checkout": {"method": "POST", "path": "/wp-json/wc/store/v1/checkout", "before": ["get_cart"],
                     "headers": {"Nonce": "{nonce}"},
                     "json": {"billing_address": WC_BILLING, "shipping_address": {k: v for k, v in WC_BILLING.items() if k != "email"},
                              "payment_method": "{payment_method}"},
                     "extract": {"order_id": "json:order_id", "order_status": "json:status"}},
        "view_order": {"path": "/my-account/view-order/{order_id}/"},
        "my_orders": {"path": "/my-account/orders/", "extract": {"order_ids": r"regexall:view-order/(\d+)"}},
        "account": {"path": "/my-account/edit-account/"},
        "stock": {"path": "/wp-json/wc/v3/products/{product.id}", "auth": WC_ADMIN, "extract": {"stock": "json:stock_quantity"}},
        "restock": {"method": "PUT", "path": "/wp-json/wc/v3/products/{product.id}", "auth": WC_ADMIN,
                    "json": {"manage_stock": True, "stock_quantity": "{stock}"}},
        "order": {"path": "/wp-json/wc/v3/orders/{order_id}", "auth": WC_ADMIN,
                  "extract": {"status": "json:status", "total": "json:total", "line_totals": "json:line_items[*].total",
                              "shipping": "json:shipping_total", "tax": "json:total_tax"}},
        "count_orders": {"path": "/wp-json/wc/v3/orders", "auth": WC_ADMIN, "query": {"search": "{account.email}", "per_page": 1},
                         "extract": {"count": "header:X-WP-Total"}},
        "set_status": {"method": "PUT", "path": "/wp-json/wc/v3/orders/{order_id}", "auth": WC_ADMIN, "json": {"status": "{status}"}},
        "cleanup": {"method": "DELETE", "path": "/wp-json/wc/v3/orders/{order_id}", "auth": WC_ADMIN, "query": {"force": "true"}},
    },
    "pages": {"account": "/my-account/"},
    "transitions": {
        "forbidden": [["cancelled", "completed"], ["refunded", "processing"], ["failed", "completed"]],
        "allowed": {"pending": ["processing", "on-hold", "cancelled", "failed"], "on-hold": ["processing", "cancelled"],
                    "processing": ["completed", "cancelled", "refunded"], "completed": ["refunded"], "failed": ["pending", "cancelled"]},
    },
    "fault": FAULT,
    "notes": ("Store API (panier et paiement) avec la session du client, API REST v3 avec une clé d'API en lecture/écriture pour "
              "le stock et les commandes. Paiement à la livraison (cod) par défaut ; pour le test de panne, décris le parcours "
              "de paiement en ligne (checkout_journey). L'API v3 n'impose pas d'ordre entre les états : sans extension qui les "
              "contrôle, le test des transitions échouera, et c'est un constat utile."),
}

SHOPIFY_API = "/admin/api/2025-01"
SHOPIFY_ADMIN = {"X-Shopify-Access-Token": "${SHOPIFY_ADMIN_TOKEN}"}
SHOPIFY = {
    "platform": "shopify",
    "base_url": "https://ma-boutique-dev.myshopify.com",
    "environment": "staging",
    "product": {"variant_id": 0, "inventory_item_id": 0, "location_id": 0},
    "accounts": ACCOUNTS,
    "money": {"minor_units": False},
    "actions": {
        "login": {"method": "POST", "path": "/account/login", "ok": [200],
                  "form": {"form_type": "customer_login", "customer[email]": "{account.email}", "customer[password]": "{account.password}"}},
        "add_to_cart": {"method": "POST", "path": "/cart/add.js", "json": {"id": "{product.variant_id}", "quantity": "{qty}"}},
        "cart": {"path": "/cart.js", "extract": {"cart_qty": "json:item_count"}},
        "checkout": {"method": "POST", "path": SHOPIFY_API + "/orders.json", "headers": SHOPIFY_ADMIN,
                     "json": {"order": {"email": "{account.email}", "financial_status": "pending",
                                        "inventory_behaviour": "decrement_obeying_policy",
                                        "line_items": [{"variant_id": "{product.variant_id}", "quantity": "{qty}"}]}},
                     "extract": {"order_id": "json:order.id", "total": "json:order.total_price"}},
        "view_order": {"path": "/account/orders/{order_id}"},
        "account": {"path": "/account"},
        "stock": {"path": SHOPIFY_API + "/inventory_levels.json", "headers": SHOPIFY_ADMIN,
                  "query": {"inventory_item_ids": "{product.inventory_item_id}", "location_ids": "{product.location_id}"},
                  "extract": {"stock": "json:inventory_levels[0].available"}},
        "restock": {"method": "POST", "path": SHOPIFY_API + "/inventory_levels/set.json", "headers": SHOPIFY_ADMIN,
                    "json": {"location_id": "{product.location_id}", "inventory_item_id": "{product.inventory_item_id}", "available": "{stock}"}},
        "order": {"path": SHOPIFY_API + "/orders/{order_id}.json", "headers": SHOPIFY_ADMIN,
                  "extract": {"status": "json:order.financial_status", "total": "json:order.total_price",
                              "line_prices": "json:order.line_items[*].price", "line_qtys": "json:order.line_items[*].quantity",
                              "shipping": "json:order.total_shipping_price_set.shop_money.amount",
                              "tax": "json:order.total_tax", "discount": "json:order.total_discounts"}},
        "count_orders": {"path": SHOPIFY_API + "/orders.json", "headers": SHOPIFY_ADMIN,
                         "query": {"email": "{account.email}", "status": "any", "limit": 250, "fields": "id"},
                         "extract": {"count": "count:json:orders"}},
        "cleanup": {"method": "POST", "path": SHOPIFY_API + "/orders/{order_id}/cancel.json", "headers": SHOPIFY_ADMIN, "json": {}},
    },
    "pages": {"account": "/account"},
    "fault": FAULT,
    "notes": ("Sur une boutique de développement Shopify : les commandes de test sont créées par l'API Admin "
              "(jeton d'une app personnalisée, droits orders et inventory), le stock respecte la politique du produit "
              "(decrement_obeying_policy). Comptes clients « classiques » pour la connexion ; avec les nouveaux comptes "
              "clients (code par e-mail), l'isolation et l'autorisation passent par un parcours sur mesure. Shopify gère "
              "lui-même les états des commandes : le test des transitions vise surtout vos apps et votre back-office."),
}

YOUCAN_API = "https://api.youcan.shop"
YOUCAN_ADMIN = {"type": "bearer", "token": "${YOUCAN_TOKEN}"}
YOUCAN = {
    "platform": "youcan",
    "base_url": "https://ma-boutique.youcan.shop",
    "environment": "staging",
    "product": {"id": "", "variant_id": "", "price": 0, "shipping_estimation_id": ""},
    "accounts": {k: dict(v, customer_id="") for k, v in ACCOUNTS.items()},
    "money": {"minor_units": False},
    "actions": {
        "add_to_cart": {"method": "GET", "path": "/products/{product.id}"},
        "checkout": {"method": "POST", "path": YOUCAN_API + "/orders", "auth": YOUCAN_ADMIN, "ok": [200, 201],
                     "json": {"customer_id": "{account.customer_id}",
                              "variants": [{"product_variant_id": "{product.variant_id}", "quantity": "{qty}", "price": "{product.price}"}],
                              "selected_shipping_estimation_id": "{product.shipping_estimation_id}"},
                     "extract": {"order_id": "json:id", "total": "json:total"}},
        "order": {"path": YOUCAN_API + "/orders/{order_id}", "auth": YOUCAN_ADMIN,
                  "extract": {"status": "json:status_new", "total": "json:total",
                              "line_prices": "json:variants[*].price", "line_qtys": "json:variants[*].quantity",
                              "shipping": "json:shipping.price"}},
        "stock": {"path": YOUCAN_API + "/products/{product.id}", "auth": YOUCAN_ADMIN, "extract": {"stock": "json:inventory"}},
        "set_status": {"method": "PUT", "path": YOUCAN_API + "/orders/{order_id}/status", "auth": YOUCAN_ADMIN, "json": {"status": "{status}"}},
    },
    "transitions": {"forbidden": [["canceled-by-seller", "processed"], ["closed", "open"]]},
    "fault": FAULT,
    "notes": ("API Admin de YouCan (jeton OAuth, droits orders et products). Les commandes de test sont créées pour "
              "les clients de test (customer_id) par l'API ; vérifie le champ de stock de ton produit et la présence des "
              "lignes (variants) dans la lecture d'une commande, puis ajuste les règles d'extraction. Pour "
              "l'autorisation et l'isolation côté client, ajoute login, view_order et account (parcours sur mesure)."),
}

CUSTOM = {
    "platform": "custom",
    "base_url": "https://staging.mon-app.ma",
    "environment": "staging",
    "product": {"id": ""},
    "accounts": ACCOUNTS,
    "money": {"minor_units": False},
    "actions": {
        "login": {"method": "POST", "path": "/api/login", "json": {"email": "{account.email}", "password": "{account.password}"},
                  "extract": {"token": "json:token"}},
        "add_to_cart": {"method": "POST", "path": "/api/cart", "headers": {"Authorization": "Bearer {token}"},
                        "json": {"product_id": "{product.id}", "quantity": "{qty}"}},
        "checkout": {"method": "POST", "path": "/api/orders", "headers": {"Authorization": "Bearer {token}", "Idempotency-Key": "{idempotency_key}"},
                     "json": {}, "extract": {"order_id": "json:id", "total": "json:total"}},
        "view_order": {"path": "/api/orders/{order_id}", "headers": {"Authorization": "Bearer {token}"}},
        "account": {"path": "/api/me", "headers": {"Authorization": "Bearer {token}"}},
    },
    "vars": {"idempotency_key": ""},
    "fault": FAULT,
    "notes": "Décris les appels de ton app : chaque test indique les actions qui lui manquent.",
}

TEMPLATES = {
    "woocommerce": {"label": "WooCommerce", "profile": WOOCOMMERCE},
    "shopify": {"label": "Shopify", "profile": SHOPIFY},
    "youcan": {"label": "YouCan", "profile": YOUCAN},
    "custom": {"label": "Parcours sur mesure", "profile": CUSTOM},
}

REQUIRED = {
    "concurrency": ("add_to_cart", "checkout", "stock"),
    "idempotency": ("add_to_cart", "checkout"),
    "authorization": ("view_order",),
    "outage": (),
    "integrity": ("add_to_cart", "checkout", "order", "stock"),
    "isolation": ("account",),
    "transitions": (),
}


def template(name):
    if name not in TEMPLATES:
        raise KeyError(name)
    return copy.deepcopy(TEMPLATES[name]["profile"])


def coverage(profile):
    """For each test, the actions the profile still lacks (empty: ready)."""
    actions = profile.get("actions") or {}
    out = {}
    for tid in policy.IDS:
        missing = [a for a in REQUIRED[tid] if a not in actions]
        if tid == "outage" and "fault_on" not in actions and not profile.get("checkout_journey"):
            missing.append("fault_on ou checkout_journey")
        if tid == "transitions" and not (profile.get("transitions") or {}).get("forbidden") and "history" not in actions:
            missing.append("transitions.forbidden ou history")
        out[tid] = missing
    return out


def secrets_used(profile):
    return sorted(set(re.findall(r"\$\{([A-Z][A-Z0-9_]*)\}", json.dumps(profile))))


def validate(profile):
    """Checks the shape of a profile; returns it, or raises ValueError with a French message."""
    if not isinstance(profile, dict):
        raise ValueError("le profil doit être un objet JSON")
    url = str(profile.get("base_url", ""))
    if not url.startswith(("http://", "https://")):
        raise ValueError("base_url doit commencer par http:// ou https://")
    if profile.get("environment") not in policy.ENVIRONMENTS:
        raise ValueError("environment doit valoir staging ou production")
    actions = profile.get("actions")
    if not isinstance(actions, dict) or not actions:
        raise ValueError("le profil doit décrire au moins une action")
    for name, spec in actions.items():
        if not re.match(r"^[a-z_]{2,30}$", name):
            raise ValueError(f"nom d'action invalide : {name}")
        if not isinstance(spec, dict) or not isinstance(spec.get("path", ""), str):
            raise ValueError(f"action {name} : un objet avec un chemin est attendu")
        if str(spec.get("method", "GET")).upper() not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise ValueError(f"action {name} : méthode inconnue")
        for first in spec.get("before") or []:
            if first not in actions or first == name:
                raise ValueError(f"action {name} : « before » cite une action inconnue ({first})")
        for key, rule in (spec.get("extract") or {}).items():
            if not re.match(r"^(status|header:.+|json:.*|count:json:.*|regex:.+|regexall:.+|cookie:.+)$", str(rule)):
                raise ValueError(f"action {name} : règle d'extraction invalide pour {key}")
    accounts = profile.get("accounts") or {}
    if not isinstance(accounts, dict) or any(k not in ("A", "B", "C") for k in accounts):
        raise ValueError("accounts : comptes A, B et C uniquement")
    for k, acc in accounts.items():
        for field, value in acc.items():
            if "password" in field and value and not str(value).startswith("${"):
                raise ValueError(f"compte {k} : le mot de passe doit être un secret ${{...}}, jamais écrit en clair")
    if profile.get("checkout_journey") is not None and not isinstance(profile["checkout_journey"], dict):
        raise ValueError("checkout_journey doit être un parcours (objet JSON)")
    for pair in (profile.get("transitions") or {}).get("forbidden") or []:
        if not (isinstance(pair, list) and len(pair) == 2):
            raise ValueError("transitions.forbidden : paires [depuis, vers] attendues")
    if len(json.dumps(profile)) > 100_000:
        raise ValueError("profil trop long")
    return profile
