# Fiabilité du replay Android : le test des 100 replays

Avant de vendre la surveillance d'une **application mobile**, il faut prouver qu'un parcours
enregistré se rejoue sans fausse alerte. Une fausse alerte, c'est un replay qui échoue alors que
l'application n'a pas changé : chez un client, elle réveille quelqu'un pour rien et fait perdre
la confiance. Le plan SaaS fixe la barre : **100 replays de suite sans une seule fausse alerte**.

## 1. Rejouer les parcours

Il faut d'abord avoir lancé `setup.sh` une fois ([démarrage](demarrage.md)). Le replay n'appelle
aucun modèle d'IA : il ne coûte que des minutes de GitHub Actions (gratuites sur un repo public).

```bash
gh workflow run agent-testers.yml -f android_personas=malik -f ios_personas=none \
  -f replay_traces=traces/demo-app -f replay_times=50
```

Une tâche GitHub est limitée à 2 heures : fais deux exécutions de 50 plutôt qu'une de 100.
`traces/demo-app` contient le parcours de l'application de démo ; pour l'app d'un client, mets
ses parcours dans `traces/<app>/<persona>/` ([docs/replay.md](../replay.md)).

## 2. Télécharger et lire le résultat

```bash
gh run download <id run 1> -p 'replays-*' -D fiabilite/run1
gh run download <id run 2> -p 'replays-*' -D fiabilite/run2
python3 scripts/reliability.py fiabilite/
```

```text
| Persona | Parcours | Replays | Fausses alertes | Taux (max. à 95 %) | Alertes envoyées (2 de suite) | Durée médiane | p95 | Verdict |
| malik | add-task | 100 | 0 | 0 % (3.7 %) | 0 | 21.3 s | 24.8 s | prêt pour le monitoring |
```

- **Fausses alertes** : replays qui n'ont pas donné ce que le parcours avait enregistré.
- **Taux max. à 95 %** : même 0 échec sur 100 laisse un taux réel possible jusqu'à 3,7 %. Plus il y a
  de replays, plus ce chiffre baisse.
- **Alertes envoyées** : combien d'alertes le moniteur aurait envoyées avec 2 échecs de suite
  (`failures_before_alert`). Un échec isolé n'alerte pas.
- Quand un parcours diverge, le rapport dit à quelle étape et de quelle façon, pour le corriger
  ou le réparer (`-f repair=3`, [docs/replay.md](../replay.md)).

Le script renvoie le code 0 seulement si chaque parcours est prêt : on peut l'utiliser dans un
contrôle automatique.
