# Application web : espace client et tableau de bord propriétaire

L'application web permet de vendre la surveillance comme un service. Chaque entreprise cliente a
son propre espace, isolé des autres. Toi, le propriétaire, tu as un tableau de bord sur toute la
plateforme.

- **Serveur** : `webapp/`, en Python sans dépendance (bibliothèque standard), base SQLite.
- **Interface** : `web/`, en React 19, TypeScript, Vite, Tailwind CSS, TanStack Query et Recharts.
  La version compilée est livrée dans `webapp/static/` : pas besoin de Node.js sur le serveur.

## Démarrer en local

```bash
python3 -m webapp init --email moi@exemple.ma          # crée le compte propriétaire (mot de passe demandé)
WEBAPP_SECURE_COOKIES=0 python3 -m webapp serve        # http://127.0.0.1:8000
```

`WEBAPP_SECURE_COOKIES=0` n'est utile qu'en local, sans HTTPS. En production, garde la valeur par
défaut : le cookie de session n'est alors envoyé qu'en HTTPS.

Les vérifications tournent dans le même processus (un tour toutes les 30 secondes, chaque service
selon son intervalle). `--no-scheduler` les désactive, `--every 60` espace les tours.

## Sur un serveur, avec Docker

```bash
mkdir -p data
printf 'SMTP_HOST=...\nSMTP_USER=...\nSMTP_PASSWORD=...\n' > .env   # tes secrets, jamais commités
docker compose up -d
docker compose exec app python3 -m webapp init --db /data/app.db --email moi@exemple.ma
```

L'application écoute sur le port 8000. Mets devant un proxy HTTPS (Caddy, Nginx ou Traefik) avec
ton nom de domaine. Toutes les données sont dans `data/app.db` : sauvegarde ce fichier.

## Ce que voit le client

| Page | Contenu |
|---|---|
| Tableau de bord | Services opérationnels, incidents en cours, disponibilité sur 30 jours, temps de réponse moyen, une carte par service avec sa courbe des dernières 24 h |
| Détail d'un service | Disponibilité, temps moyen, p95, jours avant expiration du certificat SSL sur 24 h, 7, 30 ou 90 jours ; courbe des temps de réponse avec les échecs en rouge ; disponibilité jour par jour sur 90 jours ; étapes des parcours ; incidents ; dernières vérifications ; capture d'écran du dernier échec |
| Ajouter un service | Site web (code HTTP attendu, texte attendu, délai, alerte SSL) ou parcours web (étapes : ouvrir, cliquer, remplir, vérifier un texte), avec un éditeur pas à pas ou en JSON |
| Incidents | Toutes les pannes sur 7, 30 ou 90 jours, avec leur durée et leur cause |
| Rapports | Rapport mensuel de disponibilité avec objectif (SLA), à imprimer en PDF ou télécharger |
| Alertes et page d'état | Destinataires e-mail et WhatsApp, nombre d'échecs avant alerte, page d'état publique `/status/<identifiant>` |
| Équipe | Ajout d'administrateurs (peuvent tout modifier) et de lecteurs (consultent et lancent une vérification) |

« Vérifier maintenant » lance une vérification immédiate sur n'importe quel service.

## Ce que voit le propriétaire

| Page | Contenu |
|---|---|
| Vue d'ensemble | Clients actifs, revenu mensuel selon les plans, services surveillés, vérifications et échecs sur 24 h, temps moyen, incidents en cours, vérifications heure par heure, santé de chaque client, état de l'ordonnanceur et des canaux d'alerte |
| Clients | Création d'un client avec son administrateur, changement de plan, suspension, suppression, nouveau mot de passe pour un utilisateur, accès direct à l'espace du client |
| Tests IA | Lancement d'une campagne de testeurs IA (personas Android, iOS, web) sur GitHub Actions, suivi des exécutions |
| Journal | Les 200 dernières actions : connexions, services, clients, tests |

Le sélecteur « Espace client » en haut à gauche te fait entrer dans l'espace de n'importe quel
client, avec les mêmes écrans que lui.

## Plans

| Plan | Services | Parcours | Intervalle minimal | Prix (MAD HT / mois) |
|---|---|---|---|---|
| Free | 1 | 0 | 15 min | 0 |
| Starter | 12 | 2 | 5 min | 990 |
| Pro | 38 | 8 | 1 min | 2 900 |
| Business | 100 | 15 | 1 min | 7 900 |
| Enterprise | illimité | illimité | 1 min | sur devis |

Les limites sont dans `webapp/db.py` (`PLANS`) : modifie-les à ton goût.

## Variables d'environnement

| Variable | Rôle |
|---|---|
| `WEBAPP_DB` | Base SQLite (défaut `data/app.db`) |
| `WEBAPP_SECURE_COOKIES` | `0` pour tester sans HTTPS |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Alertes par e-mail |
| `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID` | Alertes WhatsApp (API Cloud de Meta) |
| `GITHUB_TOKEN`, `GITHUB_REPO` | Tests IA : un jeton à granularité fine avec « Actions : lecture et écriture » sur le dépôt |

## Sécurité

- Mots de passe hachés avec scrypt, 10 caractères minimum ; 8 essais ratés bloquent 15 minutes.
- Session dans un cookie `HttpOnly`, `SameSite=Strict`, `Secure` ; jeton anti-CSRF sur chaque modification.
- Chaque requête est limitée à l'entreprise de l'utilisateur ; seul le propriétaire voit les autres.
- En-têtes de sécurité : Content-Security-Policy, X-Frame-Options, nosniff.
- Suspendre un client ferme ses sessions ; changer un mot de passe ferme les autres sessions.

## Modifier l'interface

```bash
cd web
npm ci
npm run dev        # http://localhost:5173, avec l'API sur le port 8000 (lance aussi python3 -m webapp serve)
npm run build      # met à jour webapp/static, à commiter avec le code
```
