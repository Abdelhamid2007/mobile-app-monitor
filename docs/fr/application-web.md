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

L'application écoute sur le port 8000 de la machine seulement (`127.0.0.1`). Mets devant un proxy
HTTPS (Caddy, Nginx ou Traefik) avec ton nom de domaine : voir « Connexion sans mot de passe »
pour sa configuration. Toutes les données sont dans `data/app.db` : sauvegarde ce fichier.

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

## Connexion sans mot de passe : clés d'accès et certificats

Deux protections, pour deux publics.

**Clés d'accès (passkeys), pour tout le monde.** Clients, exploitants et propriétaires ajoutent une
clé d'accès dans « Mon compte ». Le téléphone, l'ordinateur ou une clé USB de sécurité crée une paire
de clés : la clé privée ne quitte jamais l'appareil et se débloque avec l'empreinte, le visage ou le
code ; le serveur ne garde que la clé publique. Elle ne fonctionne que sur ton nom de domaine, donc un
faux site ne peut rien en tirer. C'est le même principe qu'un certificat client, sans fichier à
installer ni à renouveler. Ensuite :

- « Se connecter avec une clé d'accès » sur la page de connexion, sans saisir d'e-mail ;
- chacun peut désactiver la connexion par mot de passe une fois sa clé en place ;
- s'il perd toutes ses clés, un propriétaire lui donne un nouveau mot de passe (« Clients » ou
  « Équipe plateforme »), ce qui réactive la connexion par mot de passe.

Les clés d'accès demandent HTTPS (ou `localhost` pour les essais) et une adresse stable : renseigne
`WEBAPP_ORIGIN`. Changer de nom de domaine rend les clés existantes inutilisables.

**Certificats clients (mTLS), pour l'équipe plateforme.** Un propriétaire ou un exploitant n'entre
alors qu'avec un certificat installé dans son navigateur, *en plus* du mot de passe ou de la clé
d'accès. Les clients ne sont pas concernés : leur demander d'installer un certificat compliquerait
tout pour un gain faible face aux clés d'accès.

La plateforme a sa propre autorité de certification (`data/pki/`, créée au premier usage). Dans
« Mon compte » (pour soi) ou « Équipe plateforme » (le propriétaire, pour chacun), « Nouveau
certificat » propose :

- **Générer un fichier .p12** protégé par un mot de passe : à télécharger tout de suite (il n'est pas
  conservé), puis à ouvrir sur l'appareil ;
- **Signer ma demande (CSR)** : la clé privée reste sur ton poste, la plateforme ne la voit jamais.

« Révoquer » coupe l'accès immédiatement. Chaque création et révocation est dans le journal.

### Mise en place, dans cet ordre

1. Crée un certificat pour chaque membre de l'équipe et installe-le. Pour le premier, ou pour revenir
   après avoir perdu le tien, en ligne de commande sur le serveur :
   ```bash
   docker compose exec app python3 -m webapp cert --db /data/app.db --email moi@exemple.ma --out /data/moi.p12
   ```
2. Configure le proxy avec **deux adresses** : une pour les clients (sans certificat) et une pour
   l'équipe (certificat demandé), qui transmet le certificat dans l'en-tête `X-Client-Cert`. L'adresse
   des clients doit **vider** cet en-tête, et l'application ne doit être joignable que par le proxy :
   sinon n'importe qui pourrait l'envoyer lui-même.
3. Ouvre l'adresse de l'équipe : dans « Mon compte », la carte des certificats doit dire « Ton
   navigateur présente un certificat reconnu ».
4. Ajoute `WEBAPP_MTLS=staff` dans `.env` et redémarre. Un membre de l'équipe sans certificat valide
   reçoit alors une erreur 403, même avec le bon mot de passe.

Les clés d'accès sont liées à un nom de domaine : avec deux adresses, l'équipe crée ses clés sur
l'adresse de l'équipe et `WEBAPP_ORIGIN` reste vide, l'application prenant alors l'adresse de chaque
requête.

**Caddy** (`Caddyfile`, Caddy 2.8 ou plus) :

```caddy
monitor.exemple.ma {
	reverse_proxy 127.0.0.1:8000 {
		header_up -X-Client-Cert
	}
}

equipe.monitor.exemple.ma {
	tls {
		client_auth {
			mode require_and_verify
			trust_pool file /srv/monitor/data/pki/ca.pem
		}
	}
	reverse_proxy 127.0.0.1:8000 {
		header_up X-Client-Cert {http.request.tls.client.certificate_der_base64}
	}
}
```

**Nginx** :

```nginx
server {
    listen 443 ssl;
    server_name monitor.exemple.ma;
    # ssl_certificate ... (ton certificat HTTPS habituel)
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Client-Cert "";
    }
}

server {
    listen 443 ssl;
    server_name equipe.monitor.exemple.ma;
    # ssl_certificate ... (ton certificat HTTPS habituel)
    ssl_client_certificate /srv/monitor/data/pki/ca.pem;
    ssl_verify_client on;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Client-Cert $ssl_client_escaped_cert;
    }
}
```

L'application accepte dans l'en-tête un certificat PEM (brut ou encodé pour une URL), un DER en
base64 ou une empreinte SHA-256 en hexadécimal : Traefik et les autres proxys conviennent aussi. Le
proxy vérifie la chaîne ; l'application vérifie que le certificat appartient bien à la personne
connectée, qu'il n'est ni révoqué ni expiré.

**Sur Android et iPhone**, un certificat client s'installe dans les réglages (Sécurité › Chiffrement
et identifiants sur Android ; profil sur iPhone) et Chrome ou Safari le proposent ensuite ; c'est
moins fluide que sur ordinateur, ce qui est une raison de plus de le réserver à l'équipe.

## Variables d'environnement

| Variable | Rôle |
|---|---|
| `WEBAPP_DB` | Base SQLite (défaut `data/app.db`) |
| `WEBAPP_SECURE_COOKIES` | `0` pour tester sans HTTPS |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Alertes par e-mail |
| `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID` | Alertes WhatsApp (API Cloud de Meta) |
| `GITHUB_TOKEN`, `GITHUB_REPO` | Tests IA : un jeton à granularité fine avec « Actions : lecture et écriture » sur le dépôt |
| `RESULTS_PRIVATE_KEY` | Chemin de la clé privée créée par `setup.sh` (`~/.mobile-agent-testers/<owner>_<dépôt>.pem`). Sans elle, les écrans et rapports chiffrés ne peuvent pas être lus. Avec Docker, mets-la dans `data/` et indique `/data/<nom>.pem` |
| `WEBAPP_ORIGIN` | Adresse publique, par exemple `https://monitor.exemple.ma`. Les clés d'accès sont liées à ce nom de domaine |
| `WEBAPP_MTLS` | `staff` : propriétaires et exploitants doivent présenter un certificat client valide |
| `WEBAPP_MTLS_HEADER` | En-tête où le proxy transmet le certificat (défaut `X-Client-Cert`) |
| `WEBAPP_CERT_PASSWORD` | Mot de passe du `.p12` pour `python -m webapp cert`, sinon il est demandé |
| `JOURNEY_BROWSER` | Chemin d'un Chromium ou Chrome pour les scénarios, si ce n'est pas celui de Playwright |

## Sécurité

- Mots de passe hachés avec scrypt, 10 caractères minimum ; 8 essais ratés bloquent 15 minutes.
- Clés d'accès (WebAuthn) : défi à usage unique valable 5 minutes, origine et domaine vérifiés,
  compteur de signatures qui ne doit jamais reculer (signe d'une clé copiée).
- Certificats clients pour l'équipe plateforme (`WEBAPP_MTLS=staff`), vérifiés à la connexion et à
  chaque requête ; la révocation est immédiate.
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
