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

## Rôles et droits

| Rôle | Ce qu'il peut faire |
|---|---|
| Propriétaire | Tout : clients, plans, mots de passe, équipe plateforme, plus tout ce que fait un exploitant |
| Exploitant | Runners, lancement et planning des tests IA, résultats, journal, et l'espace de chaque client avec les droits d'un administrateur. Ne crée ni ne supprime de client, ne change ni plan ni mot de passe |
| Administrateur client | Dans son entreprise : services, scénarios et scripts, alertes, page d'état, équipe ; consulte les tests IA que la plateforme lui partage |
| Lecteur client | Dans son entreprise : consulte et lance une vérification, ne modifie rien |

Le propriétaire ajoute les exploitants dans « Équipe plateforme ». Chaque droit est contrôlé par le
serveur : masquer un bouton dans l'interface ne suffit jamais.

## Ce que voit le client

| Page | Contenu |
|---|---|
| Tableau de bord | Services opérationnels, incidents en cours, disponibilité sur 30 jours, temps de réponse moyen, une carte par service avec sa courbe des dernières 24 h |
| Détail d'un service | Disponibilité, temps moyen, p95, jours avant expiration du certificat SSL sur 24 h, 7, 30 ou 90 jours ; courbe des temps de réponse avec les échecs en rouge ; disponibilité jour par jour sur 90 jours ; étapes des parcours ; incidents ; dernières vérifications ; capture d'écran du dernier échec |
| Ajouter un service | Site web (code HTTP attendu, texte attendu, délai, alerte SSL) ou scénario (voir plus bas), avec un éditeur pas à pas ou en JSON |
| Statistiques | Sur 7, 30 ou 90 jours : disponibilité, temps moyen et p95 jour par jour, incidents, panne cumulée, temps moyen de rétablissement (MTTR), tableau par service et par étape de scénario |
| Tests IA | Les campagnes de testeurs IA que la plateforme lui a partagées : note de chaque persona, problèmes par gravité, écrans dans leur téléphone, rapport |
| Incidents | Toutes les pannes sur 7, 30 ou 90 jours, avec leur durée et leur cause |
| Rapports | Rapport mensuel de disponibilité avec objectif (SLA), à imprimer en PDF ou télécharger |
| Alertes et page d'état | Destinataires e-mail et WhatsApp, nombre d'échecs avant alerte, page d'état publique `/status/<identifiant>` |
| Équipe | Ajout d'administrateurs (peuvent tout modifier) et de lecteurs (consultent et lancent une vérification) |

« Vérifier maintenant » lance une vérification immédiate sur n'importe quel service. Pour un
scénario, elle montre aussi chaque écran, étape par étape, dans le téléphone choisi.

## Scénarios : parcours, scripts JavaScript et écrans mobiles

Un scénario rejoue un parcours dans un vrai navigateur (Chromium, via Playwright) sur l'écran
choisi : iPhone 15, iPhone SE, Pixel 7, Galaxy S24, iPad Mini, Galaxy Tab S4 ou ordinateur.
Chaque étape est chronométrée.

- Étapes simples : ouvrir une adresse, appuyer sur un texte ou un bouton, remplir un champ,
  choisir dans une liste, appuyer sur une touche, attendre, vérifier qu'un texte est là.
- Étape **script JavaScript** : du code qui tourne dans la page, avec accès au DOM. Elle échoue
  si le code lève une erreur ou renvoie `false` ; la valeur renvoyée s'affiche. Fonctions
  disponibles : `$(sel)`, `$$(sel)`, `text(sel)`, `assert(condition, message)`,
  `await waitFor(sel ou fonction, ms)`, `await click(sel)`, `await fill(sel, valeur)`,
  `await sleep(ms)`. Exemple :

```js
await waitFor('.solde');
const montant = parseFloat(text('.solde').replace(/[^\d,]/g, '').replace(',', '.'));
assert(montant > 0, `solde invalide : ${montant}`);
return montant;
```

« Tester maintenant », dans l'éditeur, joue le scénario sans l'enregistrer et affiche chaque
écran dans le téléphone. Une fois enregistré, il tourne selon son intervalle comme un site.

Le serveur a besoin de Playwright et de Chromium (`pip install playwright && python3 -m
playwright install chromium`), ou de l'image Docker construite avec `WITH_JOURNEYS: "1"`. Deux
scénarios au plus s'essaient en même temps, tous clients confondus.

## Ce que voit le propriétaire

| Page | Contenu |
|---|---|
| Vue d'ensemble | Clients actifs, revenu mensuel selon les plans, services surveillés, vérifications et échecs sur 24 h, temps moyen, incidents en cours, vérifications heure par heure, santé de chaque client, état de l'ordonnanceur et des canaux d'alerte |
| Clients (propriétaire) | Création d'un client avec son administrateur, changement de plan, suspension, suppression, nouveau mot de passe pour un utilisateur, accès direct à l'espace du client |
| Runners | Ce qui tourne maintenant : chaque job des testeurs IA sur les runners GitHub avec son runner, son étape en cours et sa progression ; la file de l'ordonnanceur local ; les prochaines campagnes programmées. Actualisé toutes les 10 secondes |
| Lancer des tests IA | Choix des personas (Android, iOS, web), du brief, de l'app et du client ; lancement immédiat ou programmation |
| Résultats des tests IA | Note moyenne et problèmes par gravité au fil des campagnes ; pour chaque campagne : jobs et étapes, arrêt, relance des échecs, partage avec un client ; pour chaque persona : ses écrans dans un téléphone, ses problèmes (un clic sur un numéro d'écran l'affiche) et son rapport |
| Planning | Campagnes lancées tous les jours, du lundi au vendredi ou chaque semaine, à l'heure du Maroc ; lancer maintenant, mettre en pause, modifier |
| Équipe plateforme | Propriétaires et exploitants (propriétaire seulement) |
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
| `RESULTS_PRIVATE_KEY` | Chemin de la clé privée créée par `setup.sh` (`~/.mobile-agent-testers/<owner>_<dépôt>.pem`). Sans elle, les écrans et rapports chiffrés ne peuvent pas être lus. Avec Docker, mets-la dans `data/` et indique `/data/<nom>.pem` |
| `JOURNEY_BROWSER` | Chemin d'un Chromium ou Chrome pour les scénarios, si ce n'est pas celui de Playwright |

## Sécurité

- Mots de passe hachés avec scrypt, 10 caractères minimum ; 8 essais ratés bloquent 15 minutes.
- Session dans un cookie `HttpOnly`, `SameSite=Strict`, `Secure` ; jeton anti-CSRF sur chaque modification.
- Chaque requête est limitée à l'entreprise de l'utilisateur ; seul le propriétaire voit les autres.
- En-têtes de sécurité : Content-Security-Policy, X-Frame-Options, nosniff.
- Suspendre un client ferme ses sessions ; changer un mot de passe ferme les autres sessions.
- Les résultats des tests IA sont téléchargés chiffrés et déchiffrés sur le serveur ; une archive
  qui contient un lien ou un fichier hors de son dossier est refusée. Un client ne voit que les
  campagnes que la plateforme lui a partagées.
- Les scripts des scénarios tournent dans la page testée, dans un navigateur neuf à chaque
  exécution, jamais dans le serveur.

## Modifier l'interface

```bash
cd web
npm ci
npm run dev        # http://localhost:5173, avec l'API sur le port 8000 (lance aussi python3 -m webapp serve)
npm run build      # met à jour webapp/static, à commiter avec le code
```
