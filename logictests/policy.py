"""Which tests may run, where, when, and how.

Two kinds of tests:
- read tests (authorization, isolation, transitions) only read the data of the test accounts in
  "read" mode, so they may run on production, every 15 minutes to 1 hour;
- write tests (concurrency, idempotency, outage, integrity) create orders, change stock and cut
  the payment provider: staging only, launched on demand (by a person, or by the client's CI at a
  release), and only while the client's written agreement is valid.

On staging, with the agreement, the read tests also run in "full" mode: they create the orders
they need (an order of B for A to try to open, an order to move between states).
"""
import time

TESTS = [
    {"id": "concurrency", "label": "Concurrence", "kind": "write",
     "goal": "Deux clients achètent le dernier article en même temps : un seul réussit, le stock n'est jamais négatif."},
    {"id": "idempotency", "label": "Idempotence", "kind": "write",
     "goal": "Double clic sur Payer ou requête rejouée : un seul paiement et une seule commande."},
    {"id": "authorization", "label": "Autorisation", "kind": "read",
     "goal": "Le client A ne peut pas ouvrir la commande du client B en changeant l'identifiant dans l'URL ou l'API."},
    {"id": "outage", "label": "Panne du paiement", "kind": "write",
     "goal": "Prestataire de paiement bloqué pendant le paiement : commande propre et message clair."},
    {"id": "integrity", "label": "Intégrité des données", "kind": "write",
     "goal": "Total = somme des lignes (+ livraison, taxes, − remises) et stock diminué de la bonne quantité."},
    {"id": "isolation", "label": "Isolation des sessions", "kind": "read",
     "goal": "A, B et C connectés en parallèle ne voient jamais les données des autres."},
    {"id": "transitions", "label": "Transitions d'état", "kind": "read",
     "goal": "Les sauts d'état interdits (annulée → expédiée, non payée → livrée...) sont refusés."},
]
BY_ID = {t["id"]: t for t in TESTS}
IDS = [t["id"] for t in TESTS]
READ = tuple(t["id"] for t in TESTS if t["kind"] == "read")
WRITE = tuple(t["id"] for t in TESTS if t["kind"] == "write")

TRIGGERS = {
    "manual": "Lancement à la demande",
    "release": "Release (CI / webhook)",
    "weekly": "Hebdomadaire",
    "peak": "Avant un pic de trafic",
    "continuous": "En continu",
}
ON_DEMAND = ("manual", "release")
ENVIRONMENTS = ("staging", "production")
CONSENT_DAYS = 90
CONSENT_TEXT = (
    "J'autorise mobile-app-monitor à lancer sur l'environnement de pré-production {url} des tests qui créent "
    "des commandes de test, modifient le stock des produits de test et simulent une panne du prestataire de "
    "paiement. Ces tests ne sont lancés qu'à la demande ou à une release, jamais sur la production.")


def consent_valid(consent, now=None):
    now = time.time() if now is None else now
    return bool(consent) and not consent.get("revoked") and consent.get("expires", 0) > now


def plan(environment, selected, trigger, consent_ok):
    """[(test_id, mode, reason)]: mode is "full", "read" or None (skipped, with the reason)."""
    out = []
    for tid in [t for t in IDS if t in selected]:
        kind = BY_ID[tid]["kind"]
        if kind == "write":
            if environment != "staging":
                out.append((tid, None, "Jamais sur la production : ce test crée des commandes et modifie le stock."))
            elif trigger not in ON_DEMAND:
                out.append((tid, None, "Lancé seulement à la demande ou à une release, pas par une planification."))
            elif not consent_ok:
                out.append((tid, None, "Accord écrit du client manquant ou expiré pour les tests sur staging."))
            else:
                out.append((tid, "full", ""))
        else:
            full = environment == "staging" and trigger in ON_DEMAND and consent_ok
            out.append((tid, "full" if full else "read", ""))
    return out


def allowed_continuous(selected):
    return [t for t in selected if t in READ]
