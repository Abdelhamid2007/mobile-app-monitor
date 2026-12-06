"""The seven business logic tests, played against a profile (see client.py and templates.py).

Each test returns:
    {"id", "label", "mode", "status": passed | failed | error | skipped, "summary",
     "checks": [{"label", "ok", "detail"}], "evidence": [HTTP calls, redacted],
     "shots": [{"label", "jpeg": base64}], "orders": [ids created], "ms"}

Actions a profile may define (customers A, B, C; back office "admin"):
  customer: login, add_to_cart, checkout, pay, view_order, my_orders, account, cart
  admin:    admin_login, stock, restock, order, count_orders, count_payments, set_status, history,
            fault_on, fault_off, cleanup
"""
import re
import threading
import time
import uuid

from . import policy
from .client import ProfileError, VirtualClient, resolve

CUSTOMERS = ("A", "B", "C")
DENIED = (401, 403, 404, 410)
LOGIN_WORDS = ("login", "connexion", "signin", "sign-in", "account/login", "wp-login")


class Skip(Exception):
    """The profile does not allow this test (an action is missing); not a failure of the shop."""


def money(value, minor_units=False):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        n = float(value)
    else:
        s = re.sub(r"[^\d,.\-]", "", str(value))
        if "," in s and "." in s:
            s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
        elif "," in s:
            s = s.replace(",", ".")
        try:
            n = float(s)
        except ValueError:
            return None
    return n / 100 if minor_units else n


def number(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


class Run:
    """Everything one test needs: the profile, the secrets, a log, the captures."""

    def __init__(self, profile, secrets=None, mode="full", browser=None, timeout=20):
        self.profile, self.secrets, self.mode, self.timeout = profile, secrets or {}, mode, timeout
        self.browser = browser
        self.log, self.checks, self.shots, self.orders = [], [], [], []
        self.minor = bool((profile.get("money") or {}).get("minor_units"))
        self._admin = None

    # Clients
    def account(self, name):
        acc = (self.profile.get("accounts") or {}).get(name)
        if not acc:
            raise Skip(f"le compte de test {name} n'est pas défini dans le profil")
        return resolve(acc, {}, self.secrets)   # its password is a ${SECRET}

    def customer(self, name, login=True):
        c = VirtualClient(self.profile, name, self.secrets, {"account": self.account(name)}, self.timeout, self.log)
        if login and c.has("login"):
            r, _ = c.call("login")
            if not c.ok("login", r):
                raise ProfileError(f"connexion du compte {name} impossible (HTTP {r.status})")
        return c

    def anonymous(self):
        """A visitor with no account: what the login would have given (a token...) is empty."""
        given = ((self.profile.get("actions") or {}).get("login") or {}).get("extract") or {}
        return VirtualClient(self.profile, "anonyme", self.secrets, {k: "" for k in given}, self.timeout, self.log)

    def admin(self):
        if self._admin is None:
            self._admin = VirtualClient(self.profile, "back-office", self.secrets, {}, self.timeout, self.log)
            if self._admin.has("admin_login"):
                r, _ = self._admin.call("admin_login")
                if not self._admin.ok("admin_login", r):
                    raise ProfileError(f"connexion au back-office impossible (HTTP {r.status})")
        return self._admin

    def has(self, action):
        return action in (self.profile.get("actions") or {})

    def need(self, *actions):
        missing = [a for a in actions if not self.has(a)]
        if missing:
            raise Skip(f"action(s) absente(s) du profil : {', '.join(missing)}")

    # Results
    def check(self, label, ok, detail=""):
        self.checks.append({"label": label, "ok": bool(ok), "detail": str(detail)[:500]})
        return bool(ok)

    def note(self, label, detail=""):
        self.checks.append({"label": label, "ok": None, "detail": str(detail)[:500]})

    def shoot(self, label, url, client=None):
        if not self.browser or len(self.shots) >= 6:
            return
        jpeg = self.browser.capture(url, client.cookies() if client else [])
        if jpeg:
            self.shots.append({"label": label, "jpeg": jpeg})

    # Shop operations
    def stock(self):
        r, v = self.admin().call("stock")
        n = number(v.get("stock"))
        if n is None:
            raise ProfileError(f"stock illisible (HTTP {r.status})")
        return n

    def restock(self, n):
        if self.has("restock"):
            r, _ = self.admin().call("restock", stock=n)
            if not self.admin().ok("restock", r):
                raise ProfileError(f"remise en stock impossible (HTTP {r.status})")
            return True
        return False

    def buy(self, client, qty=1, pay=True, **extra):
        """Add to cart, check out (and pay): (ok, order_id, response, values)."""
        r, _ = client.call("add_to_cart", qty=qty)
        if not client.ok("add_to_cart", r):
            return False, None, r, {}
        r, v = client.call("checkout", qty=qty, **extra)
        ok = client.ok("checkout", r) and v.get("order_id") not in (None, "")
        if ok and pay and client.has("pay"):
            r2, v2 = client.call("pay", order_id=v["order_id"], **extra)
            v.update(v2)
            ok, r = client.ok("pay", r2), r2
        if v.get("order_id") not in (None, ""):
            self.orders.append(v["order_id"])
        return ok, v.get("order_id"), r, v

    def order(self, order_id):
        r, v = self.admin().call("order", order_id=order_id)
        if not self.admin().ok("order", r):
            raise ProfileError(f"commande {order_id} illisible dans le back-office (HTTP {r.status})")
        return v

    def count(self, action, account):
        if not self.has(action):
            return None
        r, v = self.admin().call(action, account=account)
        return number(v.get("count"))

    def markers(self, name):
        acc = self.account(name)
        found = [str(acc[k]) for k in ("marker", "email", "name") if acc.get(k)]
        return [m for m in found if len(m) >= 4]

    def cleanup(self):
        if self.has("cleanup") and self.orders:
            for oid in self.orders:
                try:
                    self.admin().call("cleanup", order_id=oid)
                except Exception:
                    pass


def parallel(fns):
    """Runs the functions at the same instant (a barrier), returns their results in order."""
    barrier = threading.Barrier(len(fns))
    out = [None] * len(fns)

    def go(i, fn):
        try:
            barrier.wait(timeout=30)
        except threading.BrokenBarrierError:
            pass
        try:
            out[i] = fn()
        except Exception as e:   # kept as the result: the test decides
            out[i] = e
    threads = [threading.Thread(target=go, args=(i, f)) for i, f in enumerate(fns)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def denied(response):
    if response.status in DENIED or response.status in (301, 302, 303, 307, 308):
        return True
    return response.url != "" and any(w in response.url.lower() for w in LOGIN_WORDS)


# The tests
def concurrency(run):
    run.need("add_to_cart", "checkout", "stock")
    rounds = int(run.profile.get("rounds", 3))
    failures = 0
    for i in range(1, rounds + 1):
        if not run.restock(1) and run.stock() != 1:
            raise ProfileError("le stock du produit de test doit être à 1 (ajoute l'action restock au profil)")
        a, b = run.customer("A"), run.customer("B")
        for c in (a, b):
            r, _ = c.call("add_to_cart", qty=1)
            if not c.ok("add_to_cart", r):
                raise ProfileError(f"ajout au panier impossible pour {c.name} (HTTP {r.status})")

        def checkout(c):
            def go():
                r, v = c.call("checkout", qty=1)
                ok = c.ok("checkout", r) and v.get("order_id") not in (None, "")
                if ok and c.has("pay"):
                    r2, _ = c.call("pay", order_id=v["order_id"])
                    ok, r = c.ok("pay", r2), r2
                if v.get("order_id"):
                    run.orders.append(v["order_id"])
                return ok, r
            return go
        results = parallel([checkout(a), checkout(b)])
        if any(isinstance(x, Exception) for x in results):
            raise next(x for x in results if isinstance(x, Exception))
        wins = sum(1 for ok, _ in results if ok)
        after = run.stock()
        good = run.check(f"Tour {i} : une seule commande acceptée", wins == 1, f"{wins} commande(s) acceptée(s) sur 2")
        good &= run.check(f"Tour {i} : stock jamais négatif", after >= 0, f"stock final : {after}")
        good &= run.check(f"Tour {i} : stock cohérent", after == 1 - wins, f"stock 1 − {wins} vendu(s) = {1 - wins}, lu : {after}")
        crashed = [r.status for ok, r in results if not ok and (r.status >= 500 or r.status == 0)]
        if crashed:
            run.note(f"Tour {i} : refus du perdant", f"erreur serveur HTTP {crashed[0]} au lieu d'un message « rupture de stock »")
        failures += 0 if good else 1
    return failures == 0, (f"Sur {rounds} tours, le dernier article n'a été vendu qu'une fois." if not failures
                           else f"Survente ou stock incohérent sur {failures} tour(s) sur {rounds}.")


def idempotency(run):
    run.need("add_to_cart", "checkout")
    acc = run.account("A")
    before = run.count("count_orders", acc)
    pay_before = run.count("count_payments", acc)
    a = run.customer("A")
    r, _ = a.call("add_to_cart", qty=1)
    if not a.ok("add_to_cart", r):
        raise ProfileError(f"ajout au panier impossible (HTTP {r.status})")
    key = uuid.uuid4().hex

    def submit():
        r, v = a.call("checkout", idempotency_key=key, qty=1)
        if a.ok("checkout", r) and v.get("order_id") and a.has("pay"):
            a.call("pay", order_id=v["order_id"], idempotency_key=key)
        return v.get("order_id") if a.ok("checkout", r) else None
    double = parallel([submit, submit])           # double clic
    replay = submit()                             # la même requête rejouée plus tard
    ids = {str(x) for x in double + [replay] if x not in (None, "") and not isinstance(x, Exception)}
    run.orders.extend(sorted(ids))
    if before is not None:
        created = (run.count("count_orders", acc) or 0) - before
        run.check("Une seule commande créée", created == 1, f"{created} commande(s) créée(s) pour 3 envois")
    else:
        created = len(ids)
        run.check("Un seul numéro de commande renvoyé", created == 1, f"numéros reçus : {', '.join(sorted(ids)) or 'aucun'}")
    paid_ok = True
    if pay_before is not None:
        paid = (run.count("count_payments", acc) or 0) - pay_before
        paid_ok = run.check("Un seul paiement", paid == 1, f"{paid} paiement(s) enregistré(s)")
    ok = created == 1 and paid_ok
    return ok, ("Double clic et requête rejouée : une seule commande." if ok
                else f"{created} commande(s) pour un seul achat : risque de double débit.")


def authorization(run):
    run.need("view_order")
    b = run.customer("B")
    if run.mode == "full" and run.has("checkout"):
        ok, order_id, r, _ = run.buy(b)
        if not order_id:
            raise ProfileError(f"impossible de créer la commande de B (HTTP {r.status})")
    else:
        order_id = (run.profile.get("known_orders") or {}).get("B")
        if not order_id and b.has("my_orders"):
            _, v = b.call("my_orders")
            ids = v.get("order_ids") or []
            ids = ids if isinstance(ids, list) else [ids]
            order_id = ids[0] if ids else None
        if not order_id:
            raise Skip("aucune commande connue du compte B (renseigne known_orders.B dans le profil)")
    marks = run.markers("B")
    own, _ = b.call("view_order", order_id=order_id)
    if not (b.ok("view_order", own) and any(m in own.text for m in marks)):
        run.note("Contrôle de référence", "B ne voit pas ses propres repères sur sa commande : vérifie les repères du compte B")
    leaks = []
    for who, client in (("A", run.customer("A")), ("anonyme", run.anonymous())):
        for action in ("view_order", "api_order"):
            if not client.has(action):
                continue
            try:
                r, _ = client.call(action, order_id=order_id)
            except ProfileError as e:   # an anonymous visitor has no token to send
                run.note(f"{who} → commande de B ({action})", f"non testé : {e}")
                continue
            seen = [m for m in marks if m in r.text]
            safe = denied(r) or not seen
            run.check(f"{who} → commande de B ({action})", safe,
                      f"HTTP {r.status}" + (f", données de B visibles : {', '.join(seen)}" if seen and not denied(r) else ", accès refusé"))
            if not safe:
                leaks.append(f"{who} via {action}")
            if action == "view_order" and who == "A":
                run.shoot("Ce que voit A en ouvrant la commande de B", r.url, client)
    return not leaks, ("Personne d'autre que B ne peut ouvrir sa commande." if not leaks
                       else f"Fuite de données : {', '.join(leaks)} ouvre la commande de B.")


def outage(run):
    fault = run.profile.get("fault") or {}
    journey = run.profile.get("checkout_journey")
    if not run.has("fault_on") and not (journey and fault.get("block") and run.browser):
        raise Skip("ni action fault_on, ni parcours de paiement avec domaines à bloquer (et navigateur)")
    expect = fault.get("expect_message") or r"(paiement|payment).*(indisponible|échou|unavailable|failed|réessa)"
    clean = [s.lower() for s in fault.get("clean_statuses") or ["pending", "failed", "cancelled", "canceled", "on-hold", "en attente", "échoué", "annulée"]]
    stock_before = run.stock() if run.has("stock") else None
    count_before = run.count("count_orders", run.account("A"))
    ok = True
    if run.has("fault_on"):
        a = run.customer("A")
        run.admin().call("fault_on")
        try:
            paid, order_id, r, v = run.buy(a)
        finally:
            run.admin().call("fault_off")
        ok &= run.check("Pas d'erreur serveur", 0 < r.status < 500, f"HTTP {r.status}")
        ok &= run.check("Message clair au client", re.search(expect, r.text, re.I | re.S),
                        f"réponse : {r.text[:160]!r}")
        ok &= run.check("Commande non marquée payée", not paid, "le paiement a été accepté malgré la panne" if paid else "paiement refusé")
        if order_id and run.has("order"):
            status = str(run.order(order_id).get("status") or "").lower()
            ok &= run.check("Commande dans un état propre", status in clean, f"état : {status or 'inconnu'}")
    else:
        result = run.browser.play(journey, block=fault["block"])
        for s in result.get("steps", []):
            if s.get("shot") and len(run.shots) < 6:
                run.shots.append({"label": s["name"], "jpeg": s["shot"]})
        ok &= run.check("Parcours de paiement avec prestataire bloqué", result.get("ok"),
                        result.get("error") or "message clair affiché")
    if stock_before is not None:
        after = run.stock()
        created = (run.count("count_orders", run.account("A")) or 0) - count_before if count_before is not None else None
        ok &= run.check("Stock non perdu", after == stock_before or (created == 1 and after == stock_before - 1),
                        f"avant {stock_before}, après {after}")
    return ok, ("Panne du paiement gérée proprement." if ok else "La panne du prestataire laisse une commande ou un message incorrect.")


def integrity(run):
    run.need("add_to_cart", "checkout", "order", "stock")
    qty = int(run.profile.get("integrity_qty", 2))
    run.restock(max(qty + 5, 10))
    before = run.stock()
    a = run.customer("A")
    ok_buy, order_id, r, v = run.buy(a, qty=qty)
    if not order_id:
        raise ProfileError(f"commande impossible (HTTP {r.status}) : {r.text[:150]}")
    o = run.order(order_id)
    m = lambda x: money(x, run.minor)  # noqa: E731
    if o.get("line_totals") is not None:
        lines = [m(x) for x in o["line_totals"]]
    elif o.get("line_prices") is not None:
        qtys = o.get("line_qtys") or [1] * len(o["line_prices"])
        lines = [m(p) * (number(q) or 0) for p, q in zip(o["line_prices"], qtys)]
    else:
        raise ProfileError("l'action order doit extraire line_totals ou line_prices (+ line_qtys)")
    if any(x is None for x in lines):
        raise ProfileError("montant de ligne illisible")
    extra = sum(m(o.get(k)) or 0 for k in ("shipping", "tax")) - (m(o.get("discount")) or 0)
    expected, total = round(sum(lines) + extra, 2), m(o.get("total"))
    ok = run.check("Total = somme des lignes + livraison + taxes − remises", total is not None and abs(total - expected) < 0.011,
                   f"lignes {sum(lines):.2f}, ajustements {extra:+.2f}, attendu {expected:.2f}, total enregistré {total}")
    shown = m(v.get("total"))
    if shown is not None and total is not None:
        ok &= run.check("Total affiché au client = total enregistré", abs(shown - total) < 0.011, f"affiché {shown}, enregistré {total}")
    after = run.stock()
    ok &= run.check("Stock diminué de la quantité achetée", before - after == qty, f"avant {before}, après {after}, acheté {qty}")
    return ok, ("Totaux et stock exacts." if ok else "Écart entre les lignes, le total ou le stock.")


def isolation(run):
    run.need("account")
    names = [n for n in CUSTOMERS if n in (run.profile.get("accounts") or {})]
    if len(names) < 2:
        raise Skip("il faut au moins deux comptes de test (A, B, C)")
    clients = parallel([lambda n=n: run.customer(n) for n in names])
    for c in clients:
        if isinstance(c, Exception):
            raise c
    marks = {n: run.markers(n) for n in names}
    rounds = int(run.profile.get("isolation_rounds", 5))
    leaks, missing = [], 0
    for _ in range(rounds):
        pages = parallel([lambda c=c: c.call("account")[0] for c in clients])
        for c, page in zip(clients, pages):
            if isinstance(page, Exception):
                raise page
            if not any(m in page.text for m in marks[c.name]):
                missing += 1
            for other in names:
                if other != c.name and any(m in page.text for m in marks[other]):
                    leaks.append(f"{c.name} voit {other}")
    for n in names:
        run.check(f"{n} ne voit que ses données", not any(l.startswith(n + " ") for l in leaks),
                  ", ".join(sorted({l for l in leaks if l.startswith(n + ' ')})) or f"{rounds} lectures en parallèle")
    if missing:
        run.note("Repères absents", f"{missing} page(s) sans le repère de son propre compte : contrôle moins probant")
    if run.has("cart") and run.mode == "full" and run.has("add_to_cart"):
        for i, c in enumerate(clients, 1):
            c.call("add_to_cart", qty=i)
        carts = parallel([lambda c=c: c.call("cart")[1].get("cart_qty") for c in clients])
        for i, (c, q) in enumerate(zip(clients, carts), 1):
            run.check(f"Panier de {c.name} intact", number(q) == i, f"attendu {i}, lu {q}")
            leaks += [] if number(q) == i else [f"panier de {c.name}"]
    if clients and run.has("account") and run.profile.get("pages", {}).get("account"):
        run.shoot(f"Compte de {clients[0].name}", clients[0].url(run.profile["pages"]["account"]), clients[0])
    return not leaks, (f"{len(names)} sessions en parallèle, aucune fuite." if not leaks
                       else f"Sessions mélangées : {', '.join(sorted(set(leaks)))}.")


def transitions(run):
    spec = run.profile.get("transitions") or {}
    if run.mode == "full":
        forbidden = spec.get("forbidden") or []
        if not forbidden:
            raise Skip("aucune transition interdite décrite dans le profil")
        run.need("add_to_cart", "checkout", "set_status", "order")
        attempt = spec.get("attempt_action", "set_status")
        refused_all = True
        for pair in forbidden:
            src, dst = pair[0], pair[1]
            a = run.customer("A")
            _, order_id, r, _ = run.buy(a, pay=spec.get("pay_first", False))
            if not order_id:
                raise ProfileError(f"commande impossible (HTTP {r.status})")
            r, _ = run.admin().call("set_status", order_id=order_id, status=src)
            if not run.admin().ok("set_status", r):
                raise ProfileError(f"mise en état « {src} » impossible (HTTP {r.status})")
            actor = run.admin() if spec.get("attempt_as", "admin") == "admin" else a
            r, _ = actor.call(attempt, order_id=order_id, status=dst)
            now = str(run.order(order_id).get("status") or "")
            refused = now.lower() != str(dst).lower()
            refused_all &= refused
            run.check(f"{src} → {dst} refusé", refused, f"HTTP {r.status}, état final : {now}")
        return refused_all, ("Tous les sauts d'état interdits sont refusés." if refused_all
                             else "Un saut d'état interdit a été accepté.")
    allowed = {str(k).lower(): {str(x).lower() for x in v} for k, v in (spec.get("allowed") or {}).items()}
    if not allowed or not run.has("history"):
        raise Skip("en lecture, il faut le graphe des transitions autorisées et l'action history")
    ids = [x for x in (run.profile.get("known_orders") or {}).values() if x]
    if not ids:
        raise Skip("aucune commande de test connue (known_orders)")
    bad = []
    for oid in ids:
        _, v = run.admin().call("history", order_id=oid)
        states = [str(s).lower() for s in v.get("statuses") or [] if s]
        for x, y in zip(states, states[1:]):
            if x != y and y not in allowed.get(x, set()):
                bad.append(f"{oid} : {x} → {y}")
        run.check(f"Historique de la commande {oid}", not any(b.startswith(f"{oid} :") for b in bad),
                  " → ".join(states) or "aucun changement d'état")
    return not bad, ("Historique des commandes de test conforme." if not bad else f"Transition interdite constatée : {bad[0]}.")


TESTS = {"concurrency": concurrency, "idempotency": idempotency, "authorization": authorization, "outage": outage,
         "integrity": integrity, "isolation": isolation, "transitions": transitions}


def run_test(test_id, profile, secrets=None, mode="full", browser=None, timeout=20):
    meta = policy.BY_ID[test_id]
    run = Run(profile, secrets, mode, browser, timeout)
    started = time.monotonic()
    result = {"id": test_id, "label": meta["label"], "goal": meta["goal"], "mode": mode}
    try:
        if mode == "full" and test_id != "concurrency" and run.has("restock"):
            run.restock(int(profile.get("test_stock", 10)))   # enough stock, whatever the previous test left
        ok, summary = TESTS[test_id](run)
        result.update(status="passed" if ok else "failed", summary=summary)
    except Skip as e:
        result.update(status="skipped", summary=f"Non joué : {e}.")
    except ProfileError as e:
        result.update(status="error", summary=f"Profil à corriger : {e}.")
    except Exception as e:   # the shop timed out, a bug of ours: reported, never raised
        result.update(status="error", summary=f"Erreur inattendue : {type(e).__name__}: {str(e)[:200]}")
    finally:
        run.cleanup()
    result.update(checks=run.checks, evidence=run.log[-60:], shots=run.shots, orders=[str(o) for o in run.orders],
                  ms=round((time.monotonic() - started) * 1000))
    return result


def run_suite(profile, plan, secrets=None, browser=None, on_result=None, timeout=20):
    """Plays the planned tests one after the other (each with its own customers)."""
    out = []
    for test_id, mode, reason in plan:
        if mode is None:
            meta = policy.BY_ID[test_id]
            r = {"id": test_id, "label": meta["label"], "goal": meta["goal"], "mode": None, "status": "skipped",
                 "summary": reason, "checks": [], "evidence": [], "shots": [], "orders": [], "ms": 0}
        else:
            r = run_test(test_id, profile, secrets, mode, browser, timeout)
        out.append(r)
        if on_result:
            on_result(r)
    return out


def verdict(results):
    played = [r for r in results if r["status"] != "skipped"]
    if any(r["status"] == "failed" for r in played):
        return "failed"
    if any(r["status"] == "error" for r in played):
        return "error"
    return "passed" if played else "skipped"
