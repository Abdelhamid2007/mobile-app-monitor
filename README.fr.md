<div align="center">

<img src="assets/logo.svg" alt="" width="96" height="96">

# mobile-app-monitor

**Monitoring et tests par IA des sites web et des applications mobiles, pensés pour les entreprises au Maroc.**

[![Tests](https://github.com/Abdelhamid2007/mobile-app-monitor/actions/workflows/tests.yml/badge.svg)](https://github.com/Abdelhamid2007/mobile-app-monitor/actions/workflows/tests.yml)
[![Licence : MIT](https://img.shields.io/badge/licence-MIT-green)](LICENSE)
![iOS + Android](https://img.shields.io/badge/plateformes-iOS%20%2B%20Android-blue)
![Web](https://img.shields.io/badge/plateformes-Web-blue)

**[Exemples](docs/examples.md)** · **[Configuration](docs/configuration.md)** · **[FAQ](docs/faq.md)** · **[Personas](personas.json)** · **[Contribuer](CONTRIBUTING.md)**

<sub>[English](README.md) · Français</sub>

</div>

> **Statut : en développement.** mobile-app-monitor est construit sur
> [mobile-agent-testers](https://github.com/pierridotite/mobile-agent-testers) de Pierre Raffalli (MIT).
> Aujourd'hui, le code fait ce que fait le projet d'origine : des testeurs IA qui utilisent votre application
> sur de vrais émulateurs et simulateurs, et qui signalent ce qui ne va pas. L'objectif est un service
> par abonnement qui surveille aussi, dans la durée, la disponibilité et les performances des sites web
> et des applications mobiles des entreprises marocaines, en français, en arabe et en anglais.

## Ce que fait le projet aujourd'hui

Aucun script de test à écrire. Chaque testeur est un agent Claude Code qui dispose de son propre
simulateur iOS ou émulateur Android sur GitHub Actions. Il joue un persona (iPhone SE en suédois
avec la plus grande taille de texte, Pixel 7 à 200 %, iPad en allemand, arabe de droite à gauche...),
utilise votre application comme un nouvel utilisateur (ou suit la fonctionnalité que vous lui indiquez)
et rédige un rapport de bugs avec des captures d'écran. Compatible Flutter, React Native, Expo, Kotlin et
Swift natifs, Kotlin Multiplatform, Capacitor et .NET MAUI.

Les runners GitHub sont gratuits pour les dépôts publics. Vous ne payez que le modèle, avec votre
abonnement Claude ou une clé API : entre 0,15 $ et 0,55 $ par téléphone environ dans [ces exécutions](docs/runs/).

## Démarrage rapide

Première fois ? Suis le [guide de démarrage](docs/fr/demarrage.md) : il remplace la clé de chiffrement du modèle par la tienne.

```bash
gh repo fork Abdelhamid2007/mobile-app-monitor --clone --fork-name my-monitor
cd my-monitor && ./setup.sh           # paire de clés + secrets + jeton Claude (Windows : .\setup.ps1)
gh workflow run agent-testers.yml     # démo : 2 testeurs Android + 2 iOS, ~20 min
bash scripts/collect.sh <run id>      # déchiffre les rapports, écrit runs/<id>/SUMMARY.md
```

Puis sur votre propre application :

```bash
gh workflow run agent-testers.yml -f source_repo=vous/app -f app_id=com.vous.app \
  -f android_personas=anna,malik -f ios_personas=clara,jonas
```

Testeurs marocains : `salma`, `youssef`, `fatima` (Android), `imane` (iOS), `karim`, `nadia` (web), en arabe du Maroc ou en français. Ajoute `-f brief=briefs/fr.md` pour des rapports en français :

```bash
gh workflow run agent-testers.yml -f source_repo=vous/app -f app_id=com.vous.app \
  -f android_personas=salma,youssef,fatima -f ios_personas=imane -f brief=briefs/fr.md
```

Tous les paramètres (builds, briefs, rapports de bugs, modèles moins chers, arguments de build, vidéo)
et les frameworks pris en charge : [docs/configuration.md](docs/configuration.md) (en anglais).

<details>
<summary>Ce que trouve l'exécution de démo</summary>

L'application de démo contient [11 bugs volontaires](demo-app/BUGS.md). Lors d'[une exécution](docs/runs/),
les 4 testeurs de démo en ont trouvé 9 (2 à 7 minutes par agent, environ 21 minutes pour l'ensemble,
builds compris), plus de vrais problèmes que personne n'avait placés (un bouton sous la barre de
navigation Android, des données perdues après un redémarrage). Coût du modèle : 0,87 $ pour les 4.

</details>

## Monitoring de sites web

`python3 -m monitor` vérifie des sites toutes les quelques minutes (code HTTP, temps de réponse, texte attendu, expiration SSL), garde l'historique dans SQLite avec la disponibilité sur 24 h, 7 jours et 30 jours, et alerte par e-mail et WhatsApp, en français. Aucune dépendance : [docs/fr/monitoring.md](docs/fr/monitoring.md).

## Les six usages

Chaque persona explore votre application comme un nouvel utilisateur et signale ce qui le bloque,
avec des captures d'écran numérotées. Une exécution peut aussi suivre une fonctionnalité de bout en bout,
reproduire un rapport de bug, rédiger un rapport d'amélioration, comparer deux versions ou tester un site
web sur téléphone. Un usage par exécution, choisi avec les paramètres ci-dessus.

<details>
<summary>Les six usages, un par un</summary>

| Usage | Ce que vous obtenez |
|---|---|
| **Explorer comme de nouveaux utilisateurs** (par défaut) | Chaque persona essaie d'atteindre son objectif et signale ce qui le bloque, avec des captures numérotées. |
| **Tester une fonctionnalité de bout en bout** | Votre brief fait passer chaque agent par tout un parcours : appuis, balayages, saisie, redémarrages, liens profonds. Celui d'[AnkiDroid](briefs/ankidroid.md) a trouvé le champ Verso d'une nouvelle carte caché derrière le clavier. |
| **Reproduire un rapport de bug** | Chaque téléphone répond oui, non ou incertain, avec captures ([brief](briefs/reproduce.md)). |
| **Obtenir un rapport d'amélioration** | Où chaque persona a hésité, ce qu'il attendait, quoi changer en premier ([brief](briefs/improve.md)). |
| **Comparer deux versions** | Les mêmes personas sur deux branches ou deux builds, puis un tableau des objectifs, scores et problèmes ([comment](docs/compare-versions.md)). |
| **Tester un site web sur téléphone** | Les mêmes personas dans le navigateur d'un téléphone, sur n'importe quel site ou application web. Fonctionne sur les runners Linux gratuits ([configuration](docs/configuration.md)). |

</details>

Tout modèle compatible avec l'API Anthropic fonctionne, de Claude Haiku à OpenRouter, DeepSeek, Kimi,
GLM, MiniMax ou Qwen ; la qualité des résultats dépend de la façon dont le modèle lit les captures
([docs/cheaper-models.md](docs/cheaper-models.md)). Maestro ou Appium exécutent les tests que vous écrivez ;
ces agents cherchent ce que personne n'a pensé à tester ([comparaison](docs/compare.md)).

## Tous les écrans sur une seule carte

<img src="assets/dashboard.png" alt="La carte de LocalSend : chaque écran sous forme de carte, lue de gauche à droite depuis le lancement, une ligne de couleur par testeur, des pointillés là où seul le robot est passé, une vue d'ensemble à droite" width="100%">

Chaque écran atteint par les testeurs, avec le parcours de chacun dans sa propre couleur et une carte
de chaleur des appuis. Choisissez un appareil dans le menu Device pour voir les écrans à son format
(téléphone ou tablette) et sa propre carte de chaleur. Commentez un écran, ou transformez ce qui ne va
pas en vérification.

Une démo en ligne de la carte est disponible sur le [site du projet d'origine](https://pierridotite.github.io/mobile-agent-testers/).

Sur votre propre exécution : `python3 scripts/dashboard.py runs/<id>`. Tout tourne sur votre machine et
les résultats ne la quittent jamais ([docs/dashboard.md](docs/dashboard.md)).

## Chaque bug devient un test

Un testeur qui trouve un bug a suivi un chemin qu'aucun script n'aurait écrit. Chaque testeur Android
conserve ce chemin sous forme de trace, chaque appui portant le nom de l'élément sous le doigt. Avec
`-f replay_path=true`, le chemin est rejoué sur le même téléphone juste après l'agent, sans modèle.
Une vérification ajoutée sur la carte intègre le bug au test : le replay indique `bug` tant qu'il est
présent et `fixed` une fois corrigé ([docs/replay.md](docs/replay.md)).

Les traces suivent Explore-Compile-Replay, le format ouvert de Pierre Raffalli qui compile le parcours
d'un agent en flow [Maestro](https://maestro.dev). Android uniquement pour l'instant ; ECR est un brouillon.

<p align="center"><a href="https://github.com/pierridotite/explore-compile-replay"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/ecr-button-dark.svg"><img src="assets/ecr-button-light.svg" alt="Explore-Compile-Replay : chaque bug devient un test" width="320" height="54"></picture></a></p>

## Exécutions réelles

Ces exécutions ont été réalisées par le projet d'origine, sur des applications open source, sans
rien y placer. Sur [LocalSend](https://github.com/localsend/localsend) (Flutter, 100k étoiles),
20 téléphones dans 14 langues ont trouvé 46 bugs distincts en 69 minutes, pour 4,62 $ de modèle.
L'un d'eux est bloquant : sur un iPhone SE en suédois avec la plus grande taille de texte, impossible
d'envoyer un message texte.

<details>
<summary>Les trois exécutions : LocalSend, AnkiDroid, l'exemple d'animations de Flutter</summary>

| Application | Téléphones | Ce que les agents ont trouvé | Durée, coût du modèle |
|---|---|---|---|
| [LocalSend](https://github.com/localsend/localsend) (Flutter, 100k étoiles) | 20 : 10 Android, 10 iOS, 14 langues | 46 bugs distincts, dont 1 bloquant : sur un iPhone SE en suédois avec la plus grande taille de texte, impossible d'envoyer un message texte | 69 min, 4,62 $ |
| [AnkiDroid](https://github.com/ankidroid/Anki-Android) (Kotlin, 12k étoiles, APK de production) | 10 Android | 43 problèmes distincts, dont des boutons de réponse coupés en deux à 200 % et « Get started » resté en anglais dans trois langues | moins de 10 min, 4,69 $ |
| [Exemple d'animations de Flutter](https://github.com/flutter/packages/tree/main/packages/animations/example) | 1 Android, 1 iOS | La même faute de frappe, signalée par les deux agents chacun de son côté, et une application qui ignore le mode sombre | 19 min, 0,47 $ |

</details>

34 des 46 bugs de LocalSend n'avaient rien à voir avec la taille du texte ou l'accessibilité :
parcours cassés, échecs silencieux, traductions manquantes, mises en page sur tablette. Captures,
résultats complets et commandes pour les relancer : [docs/examples.md](docs/examples.md).

## Contribuer

[CONTRIBUTING.md](CONTRIBUTING.md) indique où commence chaque partie du code et comment la tester hors
ligne. Ouvrez une issue sur [ce dépôt](https://github.com/Abdelhamid2007/mobile-app-monitor/issues)
pour un bug ou une idée.

## Crédits

mobile-app-monitor est basé sur [mobile-agent-testers](https://github.com/pierridotite/mobile-agent-testers)
de [Pierre Raffalli](https://github.com/pierridotite), publié sous licence MIT. Merci à lui et à
[ses contributeurs](https://github.com/pierridotite/mobile-agent-testers/graphs/contributors).

Construit aussi avec [Claude Code](https://docs.claude.com/en/docs/claude-code) ·
[AXe](https://github.com/cameroncooke/axe) ·
[android-emulator-runner](https://github.com/ReactiveCircus/android-emulator-runner)

## Licence

MIT. Voir [LICENSE](LICENSE) et [NOTICE](NOTICE).

Maintenu par [Abdelhamid](https://github.com/Abdelhamid2007).
