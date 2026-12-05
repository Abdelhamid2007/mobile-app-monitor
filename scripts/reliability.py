"""Is a replayed Android path reliable enough to monitor an app with it?

Reads the replays.json files written by scripts/replay_set.py (one per persona and run; give
several runs to add them up), and says for each trace how often the replay did NOT give what
the trace recorded while the app had not changed: each of those would be a false alarm.

Usage: python3 scripts/reliability.py <replays.json or folder>... [--target 100] [--threshold 2] [--json]

Gate before selling app monitoring on a path: at least --target replays (100 by default) and
not one false alarm. --threshold is the number of failures in a row that opens an incident in
the monitor (monitors.json, failures_before_alert): the report also counts how many alerts these
replays would have sent with it. Never prints any text of the app: only counts and step ids.
"""
import argparse
import json
import math
import statistics
import sys
from pathlib import Path

NOT_RUN = {"not_run", "timeout"}


def find(paths):
    files = []
    for p in map(Path, paths):
        files += sorted(p.rglob("replays.json")) if p.is_dir() else [p]
    return files


def wilson_upper(failures, n, z=1.96):
    """Upper bound of the 95 % confidence interval of a rate: 0 failures in 100 still allows up to 3.7 %."""
    if n == 0:
        return None
    p = failures / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return min(1.0, (centre + margin) / (1 + z * z / n))


def alerts_sent(outcomes_ok, threshold):
    """Incidents the monitor would open: a run of `threshold` failures in a row opens one."""
    opened, streak = 0, 0
    for ok in outcomes_ok:
        streak = 0 if ok else streak + 1
        if streak == threshold:
            opened += 1
    return opened


def collect(files):
    """Every replay of every trace, grouped by trace id (and persona)."""
    traces = {}
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print(f"{f}: ignoré ({type(e).__name__})", file=sys.stderr)
            continue
        for entry in data.get("traces", []):
            if entry.get("status") != "replayed":
                continue
            key = (data.get("persona", "?"), str(entry.get("id") or entry.get("sha256", "?")[:12]))
            t = traces.setdefault(key, {"recorded": entry.get("recorded"), "replays": [], "sha256": set()})
            t["sha256"].add(entry.get("sha256"))
            t["replays"] += [r for r in entry.get("replays", []) if r.get("outcome") not in NOT_RUN]
    return traces


def summarize(traces, target=100, threshold=2):
    rows = []
    for (persona, trace_id), t in sorted(traces.items()):
        replays = t["replays"]
        ok = [r.get("outcome") == t["recorded"] for r in replays]
        n, bad = len(ok), ok.count(False)
        times = sorted(r.get("durationMs") or 0 for r in replays)
        stops = {}
        for r in replays:
            if r.get("outcome") != t["recorded"]:
                d = (r.get("divergences") or [{}])[0] if isinstance(r.get("divergences"), list) else {}
                where = f"{d.get('type', r.get('outcome'))} à l'étape {d.get('stepId', '?')}"
                stops[where] = stops.get(where, 0) + 1
        if n >= target and bad == 0:
            verdict = "prêt pour le monitoring"
        elif bad:
            verdict = "pas prêt : le replay diverge sans que l'app ait changé"
        else:
            verdict = f"pas encore : {target - n} replays de plus nécessaires"
        rows.append({"persona": persona, "trace": trace_id, "replays": n, "as_recorded": n - bad, "false_alarms": bad,
                     "rate": round(100 * bad / n, 2) if n else None,
                     "rate_upper_95": round(100 * wilson_upper(bad, n), 2) if n else None,
                     "alerts_with_threshold": alerts_sent(ok, threshold),
                     "median_s": round(statistics.median(times) / 1000, 1) if times else None,
                     "p95_s": round(times[min(n - 1, int(round(0.95 * (n - 1))))] / 1000, 1) if times else None,
                     "trace_versions": len(t["sha256"]), "stops": stops, "verdict": verdict})
    return rows


def markdown(rows, target, threshold):
    out = [f"# Fiabilité du replay (objectif : {target} replays sans fausse alerte)", ""]
    if not rows:
        return "\n".join(out + ["Aucun replay trouvé : vérifie le chemin des fichiers replays.json.", ""])
    out += ["| Persona | Parcours | Replays | Fausses alertes | Taux (max. à 95 %) | "
            f"Alertes envoyées ({threshold} de suite) | Durée médiane | p95 | Verdict |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
    for r in rows:
        out.append(f"| {r['persona']} | {r['trace']} | {r['replays']} | {r['false_alarms']} | "
                   f"{r['rate']:g} % ({r['rate_upper_95']:g} %) | {r['alerts_with_threshold']} | {r['median_s']:g} s | "
                   f"{r['p95_s']:g} s | {r['verdict']} |")
    for r in rows:
        if r["stops"]:
            out += ["", f"**{r['trace']}** ({r['persona']}) s'arrête : " +
                    ", ".join(f"{where} ({n} fois)" for where, n in sorted(r["stops"].items(), key=lambda x: -x[1]))]
        if r["trace_versions"] > 1:
            out += ["", f"Attention : {r['trace']} a changé entre les exécutions ({r['trace_versions']} versions)."]
    out += ["", "Une fausse alerte est un replay qui ne donne pas ce que le parcours a enregistré, alors que l'app "
            "n'a pas changé. « max. à 95 % » est le taux le plus élevé compatible avec ces replays : même 0 sur 100 "
            "laisse jusqu'à 3,7 %.", ""]
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--target", type=int, default=100)
    parser.add_argument("--threshold", type=int, default=2)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rows = summarize(collect(find(args.paths)), args.target, args.threshold)
    print(json.dumps(rows, indent=2, ensure_ascii=False) if args.json else markdown(rows, args.target, args.threshold))
    return 0 if rows and all(r["verdict"] == "prêt pour le monitoring" for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
