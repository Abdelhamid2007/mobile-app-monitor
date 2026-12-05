# Monitoring de sites web

Le dossier `monitor/` vérifie des sites à intervalle régulier, garde l'historique dans une base
SQLite et prévient par e-mail et WhatsApp quand un site tombe ou revient. Il n'utilise que la
bibliothèque standard de Python (3.9 ou plus) : rien à installer.

## Ce qui est vérifié

Pour chaque site de `monitors.json` :

- le **code HTTP** (par défaut entre 200 et 399, les redirections sont suivies) ;
- le **temps de réponse** en millisecondes ;
- un **texte attendu** dans la page (`keyword`), pour détecter une page blanche ou une page d'erreur
  qui répond 200 ;
- la **date d'expiration du certificat SSL** : rappel une fois par jour quand il expire dans moins de
  `ssl_warn_days` jours (14 par défaut).

## Démarrer

```bash
cp monitors.example.json monitors.json     # puis mets tes sites dedans
python3 -m monitor check --force           # vérifie tout de suite chaque site
python3 -m monitor status                  # disponibilité sur 24 h, 7 j et 30 j
```

`check` ne vérifie que les sites dont l'intervalle est écoulé : lance-le chaque minute (cron,
ordonnanceur) et chaque site sera vérifié à son rythme. `monitors.json` et `monitor.db` ne sont
jamais commités (voir `.gitignore`), car ils peuvent nommer tes clients.

```text
Moniteur                      24 h       7 j      30 j  moy. 24 h   p95 24 h  État
site-vitrine               99.65 %   99.9 %  99.97 %     312 ms     540 ms  OK
```

## Alertes

Une **panne** est ouverte après `failures_before_alert` vérifications échouées de suite (2 par
défaut), pour ne pas réveiller quelqu'un pour une seule erreur réseau. Une alerte part à
l'ouverture, une autre au retour, avec la durée de la panne. Les heures sont à l'heure du Maroc
(`timezone`, `Africa/Casablanca` par défaut).

```text
ALERTE : Site vitrine ne répond pas correctement.
Depuis : 05/12/2026 16:40 (2 vérifications échouées de suite)
Cause : code HTTP 503 (attendu entre 200 et 399)
Adresse : https://example.ma
```

Les secrets viennent des variables d'environnement, jamais de `monitors.json` :

| Canal | Variables |
| --- | --- |
| E-mail | `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_SSL=1` pour le port 465 |
| WhatsApp | `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, `WHATSAPP_API_VERSION` (v26.0), `WHATSAPP_TEMPLATE`, `WHATSAPP_TEMPLATE_LANG` (fr) |

Les destinataires sont dans `monitors.json` : `email_to` et `whatsapp_to` (numéros au format
`+212...`).

**WhatsApp :** il faut un compte WhatsApp Business (API Cloud de Meta) avec un numéro vérifié.
WhatsApp ne livre un texte libre qu'à quelqu'un qui a écrit à ce numéro dans les 24 dernières
heures. Pour des alertes à tout moment, crée dans le gestionnaire WhatsApp un modèle de message
(catégorie « Utility ») avec une seule variable `{{1}}`, fais-le approuver, puis mets son nom dans
`WHATSAPP_TEMPLATE` : le texte de l'alerte est envoyé dans cette variable.

## Format de monitors.json

```json
{
  "monitors": [
    {"id": "site-vitrine", "name": "Site vitrine", "url": "https://example.ma",
     "interval_minutes": 5, "timeout_seconds": 15, "keyword": "Bienvenue",
     "expect_status": [200, 399], "ssl_warn_days": 14}
  ],
  "alerts": {"failures_before_alert": 2, "timezone": "Africa/Casablanca",
             "email_to": ["ops@example.ma"], "whatsapp_to": ["+212600000000"]}
}
```

`id` : lettres minuscules, chiffres, `-` et `_`. `interval_minutes` : de 1 à 1440.

## Faire tourner le service en continu

`run` vérifie ce qui est dû toutes les 60 secondes, relit `monitors.json` à chaque tour (un site
ajouté est pris en compte sans redémarrer) et régénère la page d'état. Une erreur pendant un tour
n'arrête jamais la surveillance.

```bash
python3 -m monitor run --status-page status/index.html
```

Sur un serveur, le plus simple est Docker :

```bash
mkdir -p data && cp monitors.example.json data/monitors.json   # tes sites
printf 'SMTP_HOST=...\nSMTP_USER=...\nSMTP_PASSWORD=...\n' > .env  # tes secrets, jamais commités
docker compose up -d
```

Le conteneur `monitor` tourne en permanence (redémarrage automatique) et garde l'historique dans
`data/monitor.db`. Le conteneur `status` sert la page d'état sur le port 8080.

**Où l'héberger :** un petit VPS Linux suffit (1 vCPU, 1 Go de RAM pour des centaines de sites).
Pour mesurer les temps de réponse comme un utilisateur marocain, et pour les clients qui exigent
que les données restent au Maroc, prends un serveur hébergé au Maroc. GitHub Actions ne convient
pas : son déclencheur planifié prend du retard, et il est désactivé après 60 jours sans activité.

## Page d'état publique

```bash
python3 -m monitor statuspage --out status/index.html --title "État des services de Banque X"
```

Une page HTML autonome en français : bandeau vert ou rouge, une barre par jour sur 90 jours pour
chaque service (vert au-dessus de 99,5 %, orange au-dessus de 95 %, rouge en dessous) et les
incidents des 14 derniers jours. À publier derrière un domaine du client, par exemple
`status.client.ma`. Pour plusieurs clients, lance un `monitors.json` et une page par client.

## Rapport mensuel

```bash
python3 -m monitor report --month 2026-12 --client "Banque X" --sla 99.5
```

Écrit `rapport-2026-12.html` : disponibilité par service et objectif atteint ou non, nombre et
durée des pannes, temps de réponse moyen et p95, puis la liste des incidents. Ouvre-le dans un
navigateur et imprime-le en PDF (Ctrl+P, « Enregistrer au format PDF ») pour l'envoyer au client.
Sans `--month`, c'est le mois précédent.
