# RUM : mesurer les vrais visiteurs

Le RUM (Real User Monitoring) mesure ce que vivent les visiteurs d'un site : chargement des pages
(Web Vitals), clics, appels API et erreurs JavaScript. Il complète le monitoring synthétique, qui
teste le site avec un robot.

## Installer

1. Dans l'application : **Projets RUM → Nouveau projet**, avec les domaines du site (ex. `boutique.ma`, `*.boutique.ma`).
2. Onglet **Installation et réglages** : copier les deux lignes dans le `<head>` de chaque page.

```html
<script src="https://VOTRE-PLATEFORME/rum/v1/rum.js"></script>
<script>
  MAMRum.init({ key: "rum_...", endpoint: "https://VOTRE-PLATEFORME", release: "2.3.0" });
  // après la connexion : MAMRum.setUser("id-client") ; à la déconnexion : MAMRum.logout()
</script>
```

`logout()` et `switchUser(id)` envoient ce qui reste, puis changent aussitôt de session et effacent l'utilisateur.
Les appels `fetch` et XHR vers le même domaine (ou `traceOrigins`) reçoivent un en-tête W3C `traceparent` :
le `trace_id` de l'événement permet de retrouver la trace côté serveur.

## Classement des envois

Chaque événement reçu par `POST /rum/v1/collect?key=…` est classé, dans cet ordre :

| Code | Raison |
| --- | --- |
| `ERR_RATE_LIMIT` | Plus d'événements que la limite du projet (par minute, avec un pic autorisé) |
| `ERR_DOMAIN` | L'origine n'est pas dans les domaines autorisés |
| `ERR_SCHEMA` | Champ obligatoire manquant (`event_id`, `session_id`, `timestamp`, `type`), Web Vital négatif, CLS > 10… |
| `ERR_CLOCK_SKEW` | Horodatage à plus de 24 h dans le futur ou plus de 7 jours dans le passé |
| `ERR_DUPLICATE` | `event_id` déjà reçu pour ce projet |
| `VALID` | Enregistré |

La réponse (202) donne le code de chaque événement, dans l'ordre (`results`).

## API

Toutes les routes sont limitées au client connecté ; un projet d'un autre client répond 404.

- `GET/POST /api/projects`, `GET/PUT/DELETE /api/projects/:id`, `POST /api/projects/:id/key` (nouvelle clé)
- `GET /api/projects/:id/sessions?range=24h|7d`, `GET /api/projects/:id/sessions/:session_id`
- `GET /api/projects/:id/events?type=&session_id=&trace_id=`, `GET /api/projects/:id/errors`
- `GET /api/projects/:id/vitals` : p50, p75, p95 des Web Vitals et de la durée des sessions (interpolation linéaire)

## Data Health

L'onglet **Data Health** d'un projet montre la qualité des données reçues.

- **Compteurs par minute** : chaque événement classé est compté en mémoire par `(projet, minute de réception, version du SDK, accepté/rejeté, code d'erreur)`, puis écrit en base toutes les 5 secondes ou tous les 1 000 événements (table `rum_health_minute`). L'ingestion ne fait aucune écriture de plus.
- **Échantillons rejetés** : les 20 derniers événements rejetés par projet, gardés 24 h (`rum_health_samples`), avec l'heure, le code, la version du SDK, l'URL de la page et un aperçu de 512 caractères. E-mails, téléphones (dont +212 / 06 / 07), adresses IP, numéros de carte, jetons JWT et Bearer, et paramètres `token`, `password`, `email`, `phone`, `key`, `secret` sont masqués avant l'écriture.
- **Tâche d'intégrité (toutes les 15 min)** : pour la période écoulée depuis la précédente, compte les événements `error`, `resource` et `action` orphelins (session absente, ou `view_id` sans vue) et la part des événements valides qui portent `user_id`, `release`/`app_version` et `trace_id` (`rum_integrity`). Les périodes se suivent sans trou, donc les taux sur 24 h ou 7 j sont exacts. Les lignes Data Health de plus de 30 jours sont supprimées.
- **Health Score** = acceptés ÷ reçus × (1 − taux d'orphelins) × 100. Tous les `ERR_*` comptent comme rejetés.

API (même règle : un projet d'un autre client répond 404 ; l'équipe plateforme passe `?org=`) :

- `GET /api/projects/:id/data-health/summary?range=24h|7d` : score, acceptés, rejetés, causes de rejet, taux d'orphelins, champs renseignés, versions du SDK
- `GET /api/projects/:id/data-health/timeseries?range=24h|7d` : acceptés et rejetés par 15 min (24 h) ou par heure (7 j)
- `GET /api/projects/:id/data-health/samples` : les 20 derniers rejets, du plus récent au plus ancien
