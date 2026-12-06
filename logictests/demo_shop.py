"""A small shop to try the tests on, with bugs to switch on: python3 -m logictests demo-shop --bugs idor,oversell

Bugs: oversell (no lock on the stock), double_order (no idempotency key, cart not emptied at once),
idor (any customer opens any order), outage_crash (payment provider down: error 500 and order
marked paid), bad_total (shipping counted twice), session_mix (the account page served from a
cache shared by everyone), free_transitions (any state change accepted).
"""
import json
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BUGS = ("oversell", "double_order", "idor", "outage_crash", "bad_total", "session_mix", "free_transitions")
ADMIN_KEY = "demo-admin-key"
PASSWORD = "demo-password"
SHIPPING = 30.0
ALLOWED = {"pending": {"paid", "cancelled", "failed"}, "paid": {"shipped", "refunded"}, "shipped": {"delivered"},
           "delivered": {"refunded"}, "failed": {"pending", "cancelled"}}
USERS = {"test-a@exemple.ma": "Amina Alami", "test-b@exemple.ma": "Badr Bennani", "test-c@exemple.ma": "Chaimae Chraibi"}


class Shop:
    def __init__(self, bugs=()):
        self.bugs = set(bugs)
        self.lock = threading.Lock()
        self.products = {"1": {"name": "Caftan brodé", "price": 149.90, "stock": 10}}
        self.tokens, self.carts, self.orders, self.payments, self.keys = {}, {}, {}, [], {}
        self.next_id, self.fault, self.last_page = 1000, False, None

    def take_stock(self, pid, qty):
        p = self.products[pid]
        if "oversell" in self.bugs:
            seen = p["stock"]
            time.sleep(0.05)
            if seen < qty:
                return False
            p["stock"] = seen - qty
            return True
        with self.lock:
            if p["stock"] < qty:
                return False
            p["stock"] -= qty
            return True


class Handler(BaseHTTPRequestHandler):
    shop = None

    def log_message(self, *a):
        pass

    def send(self, status, payload=None, html=None):
        body = (html or json.dumps(payload if payload is not None else {}, ensure_ascii=False)).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8" if html else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return {}

    def user(self):
        token = (self.headers.get("Authorization") or "").replace("Bearer ", "")
        return self.shop.tokens.get(token)

    def admin(self):
        return self.headers.get("X-Admin-Key") == ADMIN_KEY

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PUT(self):
        self.route("PUT")

    def do_DELETE(self):
        self.route("DELETE")

    def route(self, method):
        shop, path = self.shop, self.path.split("?")[0]
        query = dict(p.split("=", 1) for p in self.path.split("?", 1)[1].split("&") if "=" in p) if "?" in self.path else {}
        if path == "/" and method == "GET":
            return self.send(200, html="<h1>Boutique de démonstration</h1>")
        if path == "/api/login" and method == "POST":
            b = self.body()
            if b.get("email") in USERS and b.get("password") == PASSWORD:
                token = secrets.token_hex(8)
                shop.tokens[token] = b["email"]
                return self.send(200, {"token": token})
            return self.send(401, {"error": "identifiants invalides"})
        if path.startswith("/admin/"):
            return self.admin_route(method, path, query) if self.admin() else self.send(401, {"error": "clé admin"})
        email = self.user()
        if not email:
            return self.send(401, {"error": "connexion requise"})
        if path == "/api/me":
            if "session_mix" in shop.bugs and shop.last_page and time.time() - shop.last_page[0] < 0.5:
                return self.send(200, shop.last_page[1])
            page = {"email": email, "name": USERS[email]}
            shop.last_page = (time.time(), page)
            time.sleep(0.01)
            return self.send(200, page)
        if path == "/api/cart" and method == "POST":
            b = self.body()
            cart = shop.carts.setdefault(email, {})
            cart[str(b.get("product_id"))] = cart.get(str(b.get("product_id")), 0) + int(b.get("quantity") or 1)
            return self.send(200, {"qty": sum(cart.values())})
        if path == "/api/cart":
            return self.send(200, {"qty": sum(shop.carts.get(email, {}).values())})
        if path == "/api/orders" and method == "POST":
            return self.checkout(email)
        if path == "/api/my-orders":
            return self.send(200, {"orders": [o["id"] for o in shop.orders.values() if o["email"] == email]})
        m = re.match(r"^/api/orders/(\d+)(/pay)?$", path)
        if m:
            o = shop.orders.get(m.group(1))
            if not o or (o["email"] != email and "idor" not in shop.bugs):
                return self.send(404, {"error": "commande introuvable"})
            if m.group(2) and method == "POST":
                return self.pay(o)
            return self.send(200, {"id": o["id"], "email": o["email"], "name": USERS[o["email"]], "total": o["total"], "status": o["status"]})
        return self.send(404, {"error": "introuvable"})

    def checkout(self, email):
        shop = self.shop
        key = self.headers.get("Idempotency-Key") or ""
        if key and "double_order" not in shop.bugs:
            with shop.lock:
                if key in shop.keys and shop.keys[key] is None:
                    return self.send(409, {"error": "paiement déjà en cours"})
                if key in shop.keys:
                    return self.send(200, shop.orders[shop.keys[key]] | {"replayed": True})
                shop.keys[key] = None
        cart = dict(shop.carts.get(email) or {})
        if "double_order" in shop.bugs:
            time.sleep(0.05)
        else:
            shop.carts[email] = {}
        if not cart:
            return self.send(409, {"error": "panier vide"})
        for pid, qty in cart.items():
            if not shop.take_stock(pid, qty):
                shop.carts[email] = {}
                if key:
                    shop.keys.pop(key, None)
                return self.send(409, {"error": "rupture de stock"})
        shop.carts[email] = {}
        lines = [{"product": pid, "price": shop.products[pid]["price"], "qty": qty,
                  "total": round(shop.products[pid]["price"] * qty, 2)} for pid, qty in cart.items()]
        total = round(sum(l["total"] for l in lines) + SHIPPING * (2 if "bad_total" in shop.bugs else 1), 2)
        with shop.lock:
            shop.next_id += 1
            oid = str(shop.next_id)
        order = {"id": oid, "email": email, "lines": lines, "shipping": SHIPPING, "total": total, "status": "pending",
                 "history": ["pending"]}
        shop.orders[oid] = order
        if key and "double_order" not in shop.bugs:
            shop.keys[key] = oid
        return self.send(201, {"id": oid, "total": total, "status": "pending"})

    def pay(self, o):
        shop = self.shop
        if o["status"] != "pending":
            return self.send(409, {"error": "commande déjà réglée ou fermée"})
        if shop.fault:
            if "outage_crash" in shop.bugs:
                o["status"] = "paid"
                o["history"].append("paid")
                return self.send(500, {"error": "Internal Server Error"})
            o["status"] = "failed"
            o["history"].append("failed")
            for line in o["lines"]:
                with shop.lock:
                    shop.products[line["product"]]["stock"] += line["qty"]
            return self.send(402, {"error": "Le service de paiement est indisponible, réessayez dans quelques minutes. Aucun montant n'a été débité."})
        o["status"] = "paid"
        o["history"].append("paid")
        shop.payments.append({"order": o["id"], "email": o["email"], "amount": o["total"]})
        return self.send(200, {"id": o["id"], "status": "paid"})

    def admin_route(self, method, path, query):
        shop = self.shop
        m = re.match(r"^/admin/stock/(\w+)$", path)
        if m and m.group(1) in shop.products:
            if method == "PUT":
                shop.products[m.group(1)]["stock"] = int(self.body().get("stock", 0))
            return self.send(200, {"stock": shop.products[m.group(1)]["stock"]})
        email = query.get("email", "").replace("%40", "@")
        if path == "/admin/orders":
            mine = [o["id"] for o in shop.orders.values() if o["email"] == email]
            return self.send(200, {"count": len(mine), "orders": mine})
        if path == "/admin/payments":
            return self.send(200, {"count": sum(1 for p in shop.payments if p["email"] == email)})
        if path == "/admin/fault" and method == "POST":
            shop.fault = bool(self.body().get("on"))
            return self.send(200, {"fault": shop.fault})
        m = re.match(r"^/admin/orders/(\d+)(/status|/history)?$", path)
        if m and m.group(1) in shop.orders:
            o = shop.orders[m.group(1)]
            if method == "DELETE":
                shop.orders.pop(o["id"])
                return self.send(200, {})
            if m.group(2) == "/status" and method == "PUT":
                new = str(self.body().get("status"))
                if new not in ALLOWED.get(o["status"], set()) and "free_transitions" not in shop.bugs and not self.headers.get("X-Setup"):
                    return self.send(409, {"error": f"transition {o['status']} → {new} interdite"})
                o["status"] = new
                o["history"].append(new)
                return self.send(200, {"status": new})
            if m.group(2) == "/history":
                return self.send(200, {"statuses": o["history"]})
            return self.send(200, o)
        return self.send(404, {"error": "introuvable"})


def profile(base_url, environment="staging"):
    """The profile of the demonstration shop (also the example of a custom profile)."""
    admin = {"X-Admin-Key": "${DEMO_ADMIN_KEY}"}
    bearer = {"Authorization": "Bearer {token}"}
    accounts = {k: {"email": e, "name": n, "password": "${DEMO_PASSWORD}"}
                for k, (e, n) in zip("ABC", USERS.items())}
    return {
        "platform": "custom", "base_url": base_url, "environment": environment,
        "product": {"id": "1"}, "accounts": accounts, "vars": {"idempotency_key": "", "setup": "1"},   # setup: the test may put an order in any starting state
        "actions": {
            "login": {"method": "POST", "path": "/api/login", "json": {"email": "{account.email}", "password": "{account.password}"},
                      "extract": {"token": "json:token"}},
            "account": {"path": "/api/me", "headers": bearer},
            "add_to_cart": {"method": "POST", "path": "/api/cart", "headers": bearer, "json": {"product_id": "{product.id}", "quantity": "{qty}"}},
            "cart": {"path": "/api/cart", "headers": bearer, "extract": {"cart_qty": "json:qty"}},
            "checkout": {"method": "POST", "path": "/api/orders", "headers": dict(bearer, **{"Idempotency-Key": "{idempotency_key}"}),
                         "json": {}, "extract": {"order_id": "json:id", "total": "json:total"}},
            "pay": {"method": "POST", "path": "/api/orders/{order_id}/pay", "headers": bearer, "json": {}},
            "view_order": {"path": "/api/orders/{order_id}", "headers": bearer},
            "my_orders": {"path": "/api/my-orders", "headers": bearer, "extract": {"order_ids": "json:orders"}},
            "stock": {"path": "/admin/stock/{product.id}", "headers": admin, "extract": {"stock": "json:stock"}},
            "restock": {"method": "PUT", "path": "/admin/stock/{product.id}", "headers": admin, "json": {"stock": "{stock}"}},
            "order": {"path": "/admin/orders/{order_id}", "headers": admin,
                      "extract": {"status": "json:status", "total": "json:total", "line_totals": "json:lines[*].total", "shipping": "json:shipping"}},
            "count_orders": {"path": "/admin/orders", "headers": admin, "query": {"email": "{account.email}"}, "extract": {"count": "json:count"}},
            "count_payments": {"path": "/admin/payments", "headers": admin, "query": {"email": "{account.email}"}, "extract": {"count": "json:count"}},
            "set_status": {"method": "PUT", "path": "/admin/orders/{order_id}/status", "headers": dict(admin, **{"X-Setup": "{setup}"}),
                           "json": {"status": "{status}"}},
            "attempt_status": {"method": "PUT", "path": "/admin/orders/{order_id}/status", "headers": admin, "json": {"status": "{status}"}},
            "history": {"path": "/admin/orders/{order_id}/history", "headers": admin, "extract": {"statuses": "json:statuses"}},
            "fault_on": {"method": "POST", "path": "/admin/fault", "headers": admin, "json": {"on": True}},
            "fault_off": {"method": "POST", "path": "/admin/fault", "headers": admin, "json": {"on": False}},
        },
        "transitions": {"forbidden": [["cancelled", "shipped"], ["pending", "delivered"], ["refunded", "paid"]],
                        "attempt_action": "attempt_status", "allowed": {k: sorted(v) for k, v in ALLOWED.items()}},
        "fault": {"expect_message": r"paiement est indisponible"},
        "notes": "Boutique de démonstration (python3 -m logictests demo-shop) : secrets DEMO_ADMIN_KEY et DEMO_PASSWORD.",
    }


SECRETS = {"DEMO_ADMIN_KEY": ADMIN_KEY, "DEMO_PASSWORD": PASSWORD}


def serve(bugs=(), host="127.0.0.1", port=0):
    """Starts the shop in a thread; returns (server, shop, base_url)."""
    unknown = set(bugs) - set(BUGS)
    if unknown:
        raise ValueError(f"bogue inconnu : {', '.join(sorted(unknown))}")
    shop = Shop(bugs)
    handler = type("ShopHandler", (Handler,), {"shop": shop})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, shop, f"http://{host}:{server.server_port}"
