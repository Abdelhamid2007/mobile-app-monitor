# Tests de logique métier

Les tests de disponibilité disent si la boutique répond. Ceux-ci disent si elle **vend juste** : sept tests
joués contre la boutique ou l'app d'un client, depuis l'espace client (menu « Logique métier »), par une
release (webhook de CI), chaque semaine, avant un pic de trafic, ou en continu.

| Test | Ce qui est vérifié | Où |
|---|---|---|
| Concurrence | Deux clients achètent le dernier article en même temps : un seul réussit, le stock n'est jamais négatif (3 tours). | Staging |
| Idempotence | Double clic sur Payer et requête rejouée : une seule commande, un seul paiement. | Staging |
| Autorisation | A ne peut pas ouvrir la commande de B en changeant l'id (URL ou API), un visiteur non connecté non plus. | Staging et production |
| Panne du paiement | Prestataire bloqué pendant le paiement : pas d'erreur 500, message clair, commande non payée, stock non perdu. | Staging |
| Intégrité | Total = lignes + livraison + taxes − remises, total affiché = total enregistré, stock diminué de la quantité achetée. | Staging |
| Isolation des sessions | A, B et C connectés en parallèle ne voient jamais les données des autres (compte, panier). | Staging et production |
| Transitions d'état | Les sauts interdits (annulée → expédiée...) sont refusés ; en production, l'historique des commandes de test est relu. | Staging et production |

## Les règles

- **Production** : seuls Autorisation, Isolation et Transitions, en **lecture seule**, avec les comptes de test
  (A, B, C) et leurs commandes déjà connues (`known_orders`). Rien n'est créé. C'est le mode « en continu »
  (toutes les 15, 30 ou 60 minutes).
- **Staging** : les sept tests, en mode complet, **seulement à la demande ou à une release**, et seulement
  pendant que l'**accord écrit** du client est valide (90 jours). Les planifications hebdomadaires et avant
  les pics ne jouent jamais les tests qui écrivent.
- **L'accord** est signé par un administrateur du client, depuis son compte (nom et fonction, case cochée,
  texte gardé, adresse IP, journal). L'équipe de la plateforme ne peut pas le donner à sa place. Changer
  l'adresse ou l'environnement de la suite révoque les accords.
- Avant de lancer des tests qui écrivent, l'interface demande une confirmation.
- Les mots de passe et clés sont des secrets `${NOM}`, saisis une fois et jamais réaffichés ; les appels
  gardés dans le rapport les masquent.
- Une suite ne vise jamais une adresse privée (réseau interne, métadonnées du cloud), sauf
  `LOGIC_ALLOW_PRIVATE=1` (auto-hébergement, tests).

## Modèles prêts à l'emploi

- **WooCommerce** : Store API (panier, paiement à la livraison) avec la session du client, API REST v3 (clé
  d'API) pour le stock et les commandes. L'API v3 n'impose pas d'ordre entre les états : le test des
  transitions échouera sans extension qui les contrôle, et c'est un constat utile.
- **Shopify** (boutique de développement) : commandes de test par l'API Admin (app personnalisée, droits
  orders et inventory), stock qui respecte la politique du produit, comptes clients classiques.
- **YouCan** : API Admin (jeton OAuth) pour créer et lire les commandes et changer leur état ; vérifie le
  champ de stock de ton produit.
- **Sur mesure** : chaque appel (connexion, panier, paiement, commande...) se décrit en JSON. Un test à qui
  il manque une action est « non joué » et dit laquelle.

Un parcours navigateur (`checkout_journey`, même format que les scénarios) et la liste des domaines du
prestataire à couper (`fault.block`) permettent le test de panne sans toucher au serveur : les requêtes vers
CMI, Payzone, Stripe... échouent pendant le parcours, et une capture est gardée à chaque étape.

```sh
python3 -m logictests template woocommerce > profil.json   # un profil à compléter
python3 -m logictests demo-shop --bugs idor,oversell        # une boutique de démonstration avec des bogues
python3 -m logictests run --profile profil.json             # en ligne de commande (secrets dans l'environnement)
```

## À chaque release

Onglet « Planning » : crée un jeton, puis dans la CI, après le déploiement sur la pré-production :

```sh
curl -fsS -X POST https://monitor.exemple.ma/api/logic/hooks/release \
  -H "Authorization: Bearer $LOGIC_TOKEN" -H "Content-Type: application/json" \
  -d '{"version": "v2.3.0"}'
```

## Tests de charge

Pilotés par l'équipe de la plateforme avec [k6](https://k6.io), et **refusés sans accord écrit** du client :
l'accord fixe l'adresse, le nombre maximal d'utilisateurs virtuels, la durée maximale et la période. Montée,
plateau, descente ; échec au-delà de 1 % d'erreurs ou du seuil p95. Sans k6 sur le serveur (`K6_BIN`), le
script se télécharge et se lance à la main. Un seul test de charge à la fois sur la plateforme.
