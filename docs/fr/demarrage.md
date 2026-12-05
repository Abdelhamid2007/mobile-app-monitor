# Démarrage : installer mobile-app-monitor sur ton compte

Ce guide se fait une seule fois, sur ta machine, avant la première exécution.
Il faut le [GitHub CLI](https://cli.github.com) (`gh auth login` fait) et `openssl`.

## 1. Créer ta clé de chiffrement

Les rapports, captures et journaux sont chiffrés avant d'être déposés sur GitHub, car
les journaux d'un repo public sont publics. Le fichier `results_public.pem` du repo est
encore la clé du projet d'origine : tant qu'il n'est pas remplacé, le workflow refuse de
tourner.

```bash
git clone https://github.com/Abdelhamid2007/mobile-app-monitor && cd mobile-app-monitor
./setup.sh          # Windows : .\setup.ps1
```

`setup.sh` :

1. crée ta paire de clés ; la clé privée reste dans `~/.mobile-agent-testers/` sur ta machine
   (ne la partage jamais et ne la mets jamais dans le repo) ;
2. enregistre le secret `ARTIFACT_PASSPHRASE` ;
3. te demande ton jeton Claude ou ta clé API et l'enregistre comme secret ;
4. remplace `results_public.pem` par ta clé publique, puis fait le commit et le push.

Sauvegarde la clé privée (par exemple dans un gestionnaire de mots de passe) : sans elle,
les rapports déjà produits ne peuvent plus être lus.

## 2. Jeton Claude ou clé API

- **Pour tes propres essais :** un jeton d'abonnement Claude (`CLAUDE_CODE_OAUTH_TOKEN`) suffit.
- **Pour un service vendu à des clients :** utilise une clé API Anthropic (`ANTHROPIC_API_KEY`),
  sous les conditions commerciales d'Anthropic. Un abonnement personnel ne couvre pas un
  usage pour des clients.

## 3. Première exécution

```bash
gh workflow run agent-testers.yml     # démo : 2 testeurs Android + 2 iOS, ~20 min
bash scripts/collect.sh <run id>      # déchiffre les rapports dans runs/<run id>/
```

## 4. Données des clients

Les rapports sont chiffrés, mais **pas les paramètres d'une exécution** : dans un repo public,
tout le monde peut lire l'adresse du site testé, l'identifiant de l'app et le texte d'un bug à
reproduire. Le workflow affiche un avertissement dans ce cas. Pour un vrai client :

- utilise un repo privé (sur le plan gratuit, chaque minute macOS compte 10 fois) ou ton propre serveur ;
- ne mets jamais de mot de passe dans un paramètre : passe par les secrets du repo et des comptes de test.

Voir aussi [PRIVACY.md](../../PRIVACY.md).
