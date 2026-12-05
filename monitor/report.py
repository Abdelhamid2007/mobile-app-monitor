"""Public status page and monthly availability report, as standalone HTML in French.

The status page is meant to be served as a static file (one per customer). The monthly
report prints to PDF from any browser (Ctrl+P, "Save as PDF")."""
import calendar
import html
import os
import time
from datetime import datetime, timezone

from .alerts import duration, local_time

DAY = 86400
STYLE = """
:root{--ok:#16a34a;--ko:#dc2626;--warn:#d97706;--none:#d4d4d8;--ink:#18181b;--muted:#71717a}
*{box-sizing:border-box}body{font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--ink);
max-width:880px;margin:32px auto;padding:0 16px;line-height:1.45}
h1{font-size:1.6rem;margin:0 0 4px}h2{font-size:1.15rem;margin:28px 0 8px}.muted{color:var(--muted)}
.banner{padding:14px 16px;border-radius:10px;color:#fff;font-weight:600;margin:20px 0}
.banner.ok{background:var(--ok)}.banner.ko{background:var(--ko)}
.card{border:1px solid #e4e4e7;border-radius:10px;padding:14px 16px;margin:12px 0}
.row{display:flex;justify-content:space-between;gap:12px;align-items:baseline}
.bars{display:flex;gap:2px;margin-top:10px;height:28px}.bars span{flex:1;border-radius:2px;background:var(--none)}
.bars .ok{background:var(--ok)}.bars .warn{background:var(--warn)}.bars .ko{background:var(--ko)}
table{border-collapse:collapse;width:100%;font-size:.95rem}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #e4e4e7}
th{font-weight:600}td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.state-ok{color:var(--ok);font-weight:600}.state-ko{color:var(--ko);font-weight:600}
footer{margin-top:32px;font-size:.85rem;color:var(--muted)}
@media print{body{margin:0}.card{break-inside:avoid}}
"""


def esc(value):
    return html.escape(str(value), quote=True)


def pct(value):
    return "-" if value is None else f"{value:.2f} %".replace(".", ",")


def page(title, body, lang="fr"):
    return (f"<!DOCTYPE html>\n<html lang=\"{lang}\"><head><meta charset=\"utf-8\">"
            f"<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{esc(title)}</title><style>{STYLE}</style></head><body>\n{body}\n</body></html>\n")


def day_class(stats):
    if not stats["checks"]:
        return "none"
    if stats["uptime"] >= 99.5:
        return "ok"
    return "warn" if stats["uptime"] >= 95 else "ko"


def status_page(cfg, store, now=None, days=90, title="État des services"):
    now = time.time() if now is None else now
    tz = cfg["alerts"].get("timezone", "Africa/Casablanca")
    down = [m for m in cfg["monitors"] if store.open_incident(m["id"])]
    parts = [f"<h1>{esc(title)}</h1><p class=\"muted\">Mis à jour le {esc(local_time(now, tz))}</p>"]
    if down:
        parts.append(f"<div class=\"banner ko\">Incident en cours : {esc(', '.join(m['name'] for m in down))}</div>")
    else:
        parts.append("<div class=\"banner ok\">Tous les services fonctionnent normalement</div>")
    start_today = now - (now % DAY)
    for m in cfg["monitors"]:
        period = store.stats(m["id"], now - days * DAY, now + 1)
        bars = []
        for i in range(days - 1, -1, -1):
            lo = start_today - i * DAY
            s = store.stats(m["id"], lo, lo + DAY)
            label = datetime.fromtimestamp(lo, timezone.utc).strftime("%d/%m/%Y")
            tip = f"{label} : {pct(s['uptime'])}" if s["checks"] else f"{label} : pas de données"
            bars.append(f"<span class=\"{day_class(s)}\" title=\"{esc(tip)}\"></span>")
        state = ("<span class=\"state-ko\">En panne</span>" if m in down
                 else "<span class=\"state-ok\">Opérationnel</span>")
        parts.append(f"<div class=\"card\"><div class=\"row\"><strong>{esc(m['name'])}</strong>{state}</div>"
                     f"<div class=\"row muted\"><span>{days} derniers jours</span>"
                     f"<span>{pct(period['uptime'])} de disponibilité</span></div>"
                     f"<div class=\"bars\">{''.join(bars)}</div></div>")
    incidents = store.incidents(since=now - 14 * DAY)
    parts.append("<h2>Incidents des 14 derniers jours</h2>")
    names = {m["id"]: m["name"] for m in cfg["monitors"]}
    if not incidents:
        parts.append("<p class=\"muted\">Aucun incident.</p>")
    for inc in incidents:
        if inc["monitor"] not in names:
            continue
        end = (f"résolu après {duration(inc['ended'] - inc['started'])}" if inc["ended"] else "en cours")
        parts.append(f"<div class=\"card\"><div class=\"row\"><strong>{esc(names[inc['monitor']])}</strong>"
                     f"<span class=\"muted\">{esc(local_time(inc['started'], tz))}</span></div>"
                     f"<div>{esc(end)}</div></div>")
    parts.append("<footer>Surveillance par mobile-app-monitor</footer>")
    return page(title, "\n".join(parts))


def month_bounds(month):
    """'2026-12' -> (start, end) timestamps in UTC."""
    year, mon = (int(x) for x in month.split("-"))
    start = calendar.timegm((year, mon, 1, 0, 0, 0))
    end = calendar.timegm((year + (mon == 12), mon % 12 + 1, 1, 0, 0, 0))
    return start, end


MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]


def monthly_report(cfg, store, month, client="", sla=99.5):
    start, end = month_bounds(month)
    tz = cfg["alerts"].get("timezone", "Africa/Casablanca")
    year, mon = (int(x) for x in month.split("-"))
    label = f"{MONTHS[mon - 1]} {year}"
    title = f"Rapport de disponibilité, {label}" + (f", {client}" if client else "")
    rows, incident_rows = [], []
    for m in cfg["monitors"]:
        s = store.stats(m["id"], start, end)
        incs = [i for i in store.incidents(m["id"], since=start) if i["started"] < end]
        down = sum(min(i["ended"] or end, end) - max(i["started"], start) for i in incs)
        met = s["uptime"] is not None and s["uptime"] >= sla
        verdict = "-" if s["uptime"] is None else ("atteint" if met else "non atteint")
        rows.append(f"<tr><td>{esc(m['name'])}</td><td class=\"num\">{pct(s['uptime'])}</td>"
                    f"<td>{esc(verdict)}</td><td class=\"num\">{len(incs)}</td>"
                    f"<td class=\"num\">{esc(duration(down)) if incs else '0'}</td>"
                    f"<td class=\"num\">{'-' if s['avg_ms'] is None else str(s['avg_ms']) + ' ms'}</td>"
                    f"<td class=\"num\">{'-' if s['p95_ms'] is None else str(s['p95_ms']) + ' ms'}</td>"
                    f"<td class=\"num\">{s['checks']}</td></tr>")
        for i in sorted(incs, key=lambda i: i["started"]):
            ended = local_time(i["ended"], tz) if i["ended"] else "en cours"
            length = duration((i["ended"] or end) - i["started"])
            incident_rows.append(f"<tr><td>{esc(m['name'])}</td><td>{esc(local_time(i['started'], tz))}</td>"
                                 f"<td>{esc(ended)}</td><td class=\"num\">{esc(length)}</td>"
                                 f"<td>{esc(i['cause'] or '')}</td></tr>")
    body = [f"<h1>{esc(title)}</h1>",
            f"<p class=\"muted\">Période du 1er {esc(label)} au dernier jour du mois. Objectif de disponibilité : "
            f"{pct(sla)}. Heures : {esc(tz)}.</p>",
            "<h2>Disponibilité par service</h2><table><tr><th>Service</th><th class=\"num\">Disponibilité</th>"
            "<th>Objectif</th><th class=\"num\">Incidents</th><th class=\"num\">Durée des pannes</th>"
            "<th class=\"num\">Temps moyen</th><th class=\"num\">p95</th><th class=\"num\">Vérifications</th></tr>",
            *rows, "</table>", "<h2>Incidents</h2>"]
    if incident_rows:
        body += ["<table><tr><th>Service</th><th>Début</th><th>Fin</th><th class=\"num\">Durée</th>"
                 "<th>Cause</th></tr>", *incident_rows, "</table>"]
    else:
        body.append("<p>Aucun incident ce mois-ci.</p>")
    body.append("<footer>Rapport généré par mobile-app-monitor. Disponibilité = part des vérifications "
                "réussies ; p95 = 95 % des réponses sont plus rapides que cette valeur.</footer>")
    return page(title, "\n".join(body))


def write(path, text):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)   # a web server never serves a half-written page
