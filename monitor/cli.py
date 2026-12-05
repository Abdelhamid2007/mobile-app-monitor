"""Command line of the monitor: check (once), run (every minute), status, statuspage, report."""
import argparse
import os
import signal
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from . import alerts, checks, config, report
from .store import Store

DAY = 86400


def due(store, monitor, now):
    last = store.last_ts(monitor["id"])
    # 10 s of slack so that a scheduler started every N minutes never skips a beat
    return last is None or now - last >= float(monitor["interval_minutes"]) * 60 - 10


def run_checks(cfg, store, now=None, check=None, env=None, force=False, capture_dir=None):
    """Runs the checks that are due (all with force), in parallel; stores them and sends the alerts."""
    now = time.time() if now is None else now
    todo = [m for m in cfg["monitors"] if force or due(store, m, now)]
    if not todo:
        return []
    if check is None:
        def check(m):
            return checks.check(m, capture_dir)
    with ThreadPoolExecutor(max_workers=min(8, len(todo))) as pool:
        results = list(pool.map(check, todo))
    settings = cfg["alerts"]
    threshold = int(settings["failures_before_alert"])
    tz = settings.get("timezone", "Africa/Casablanca")
    out = []
    for monitor, result in zip(todo, results):
        ts = store.add_check(monitor["id"], result, now)
        state = "OK " if result["ok"] else "KO "
        detail = f"{result['ms']} ms" if result["ok"] else result["error"]
        print(f"{state} {monitor['id']}: {detail}")
        alerts.dispatch(alerts.evaluate(store, monitor, result, ts, threshold, tz), settings, env)
        out.append((monitor["id"], result))
    return out


def captures(db):
    """Screenshots of failed journeys go next to the database."""
    return os.path.join(os.path.dirname(os.path.abspath(db)), "captures")


def try_journey(path):
    """Plays one journey file now and prints each step: to write or debug a journey."""
    from . import journey
    try:
        data = journey.load(path)
    except (OSError, ValueError) as e:
        print(f"Parcours invalide : {e}", file=sys.stderr)
        return 2
    shot = os.path.splitext(path)[0] + "-echec.png"
    r = journey.run(data, screenshot=shot)
    for s in r["steps"]:
        print(f"{'OK' if s['ok'] else 'KO'}  {s['ms']:>6} ms  {s['name']}")
    print(f"{'Parcours réussi' if r['ok'] else r['error']} ({r['ms']} ms)")
    if r.get("screenshot"):
        print(f"Capture de l'échec : {r['screenshot']}")
    return 0 if r["ok"] else 1


def last_month(now=None):
    t = time.gmtime(time.time() if now is None else now)
    year, month = (t.tm_year, t.tm_mon - 1) if t.tm_mon > 1 else (t.tm_year - 1, 12)
    return f"{year}-{month:02d}"


def fmt(value, unit=""):
    return "-" if value is None else f"{value:g}{unit}" if isinstance(value, float) else f"{value}{unit}"


def status(cfg, store, now=None, stream=sys.stdout):
    now = time.time() if now is None else now
    stream.write(f"{'Moniteur':<24} {'24 h':>9} {'7 j':>9} {'30 j':>9} {'moy. 24 h':>10} {'p95 24 h':>10}  État\n")
    for m in cfg["monitors"]:
        day, week, month = (store.stats(m["id"], now - d * DAY, now + 1) for d in (1, 7, 30))
        last = store.last_checks(m["id"], 1)
        if store.open_incident(m["id"]):
            state = "EN PANNE"
        elif not last:
            state = "jamais vérifié"
        else:
            state = "OK" if last[0]["ok"] else "échec isolé (pas encore d'alerte)"
        stream.write(f"{m['id']:<24} {fmt(day['uptime'], ' %'):>9} {fmt(week['uptime'], ' %'):>9} "
                     f"{fmt(month['uptime'], ' %'):>9} {fmt(day['avg_ms'], ' ms'):>10} {fmt(day['p95_ms'], ' ms'):>10}  {state}\n")


def run_forever(args, cfg, store, sleep=time.sleep, clock=time.time, rounds=None):
    """Checks what is due every `--every` seconds until SIGTERM or Ctrl+C. Re-reads monitors.json
    each round, so a site added to the file is picked up without a restart."""
    stop = {"now": False}

    def halt(*_):
        stop["now"] = True
    if rounds is None:
        signal.signal(signal.SIGTERM, halt)
    done = 0
    while not stop["now"] and (rounds is None or done < rounds):
        started = clock()
        try:
            cfg = config.load(args.config)
        except (OSError, ValueError) as e:
            print(f"Configuration invalide, l'ancienne est gardée : {e}", file=sys.stderr)
        try:
            run_checks(cfg, store, now=started, capture_dir=captures(args.db))
            if args.status_page:
                report.write(args.status_page, report.status_page(cfg, store, title=args.title))
        except Exception as e:   # one bad round must never stop the monitoring
            print(f"Erreur pendant la vérification : {type(e).__name__}: {e}", file=sys.stderr)
        sys.stdout.flush()
        done += 1
        if rounds is None or done < rounds:
            sleep(max(1.0, args.every - (clock() - started)))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m monitor", description="Monitoring de sites web.")
    parser.add_argument("command", choices=["check", "run", "status", "statuspage", "report", "journey"])
    parser.add_argument("file", nargs="?", help="journey: the journey JSON file to play once")
    parser.add_argument("--config", default="monitors.json")
    parser.add_argument("--db", default="monitor.db")
    parser.add_argument("--force", action="store_true", help="check: every monitor, even when not due")
    parser.add_argument("--every", type=float, default=60, help="run: seconds between two rounds")
    parser.add_argument("--status-page", default=os.environ.get("STATUS_PAGE", ""),
                        help="run, statuspage: HTML file of the public status page")
    parser.add_argument("--title", default="État des services", help="title of the status page")
    parser.add_argument("--month", help="report: YYYY-MM (default: last month)")
    parser.add_argument("--client", default="", help="report: client name in the title")
    parser.add_argument("--sla", type=float, default=99.5, help="report: availability target in %%")
    parser.add_argument("--out", help="statuspage, report: output file")
    args = parser.parse_args(argv)
    if args.command == "journey":
        if not args.file:
            parser.error("journey needs the path of a journey file")
        return try_journey(args.file)
    try:
        cfg = config.load(args.config)
    except (OSError, ValueError) as e:
        print(f"Configuration invalide ({args.config}) : {e}", file=sys.stderr)
        return 2
    if args.month:
        try:
            report.month_bounds(args.month)
        except ValueError:
            print("--month attend AAAA-MM, par exemple 2026-12", file=sys.stderr)
            return 2
    store = Store(args.db)
    try:
        if args.command == "check":
            run_checks(cfg, store, force=args.force, capture_dir=captures(args.db))
        elif args.command == "run":
            return run_forever(args, cfg, store)
        elif args.command == "status":
            status(cfg, store)
        elif args.command == "statuspage":
            out = args.out or args.status_page or "status/index.html"
            report.write(out, report.status_page(cfg, store, title=args.title))
            print(f"Page d'état : {out}")
        else:
            month = args.month or last_month()
            out = args.out or f"rapport-{month}.html"
            report.write(out, report.monthly_report(cfg, store, month, args.client, args.sla))
            print(f"Rapport : {out} (imprime-le en PDF depuis le navigateur)")
    finally:
        store.close()
    return 0
