"""Alerts in French: by e-mail (SMTP) and WhatsApp (WhatsApp Business Cloud API).

An incident opens after `failures_before_alert` failed checks in a row, and closes at the
first check that passes: one alert when it opens, one when it closes. A certificate that
expires within `ssl_warn_days` sends one reminder a day.

Every secret comes from the environment, never from monitors.json:
  SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASSWORD, SMTP_FROM, SMTP_SSL=1 (port 465)
  WHATSAPP_TOKEN, WHATSAPP_PHONE_ID, WHATSAPP_API_VERSION (v26.0)
  WHATSAPP_TEMPLATE, WHATSAPP_TEMPLATE_LANG (fr): WhatsApp only delivers free text to someone
  who wrote to the number in the last 24 hours. Otherwise it needs a template approved by Meta,
  with one body variable {{1}}: the alert text is sent in it.
"""
import json
import os
import smtplib
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage

try:
    from zoneinfo import ZoneInfo
except ImportError:   # Python < 3.9
    ZoneInfo = None

PRODUCT = "mobile-app-monitor"
SSL_REMINDER_SECONDS = 24 * 3600


def local_time(ts, tz="Africa/Casablanca"):
    try:
        zone = ZoneInfo(tz) if ZoneInfo else timezone.utc
    except Exception:   # no tz database on this machine
        zone, tz = timezone.utc, "UTC"
    return datetime.fromtimestamp(ts, zone).strftime("%d/%m/%Y %H:%M") + ("" if tz != "UTC" else " UTC")


def duration(seconds):
    minutes = int(round(seconds / 60))
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} h {minutes:02d}"
    days, hours = divmod(hours, 24)
    return f"{days} j {hours} h"


def evaluate(store, monitor, result, ts, threshold, tz="Africa/Casablanca"):
    """Records what the check changes (incident opened or closed, certificate reminder)
    and returns the alerts to send, as (subject, text) pairs."""
    mid, name, url = monitor["id"], monitor["name"], monitor["url"]
    alerts = []
    incident = store.open_incident(mid)
    if result["ok"]:
        if incident:
            store.end_incident(incident["id"], ts)
            alerts.append((f"RÉTABLI : {name}",
                           f"RÉTABLI : {name} répond de nouveau.\n"
                           f"Panne de {duration(ts - incident['started'])} "
                           f"(du {local_time(incident['started'], tz)} au {local_time(ts, tz)}).\n"
                           f"Temps de réponse : {result['ms']} ms\nAdresse : {url}"))
        days = result.get("ssl_days")
        warn = float(monitor.get("ssl_warn_days", 14))
        if days is not None and days < warn:
            last = store.last_notice(mid, "ssl")
            if last is None or ts - last >= SSL_REMINDER_SECONDS:
                store.set_notice(mid, "ssl", ts)
                alerts.append((f"Certificat SSL bientôt expiré : {name}",
                               f"ATTENTION : le certificat SSL de {name} expire dans {max(days, 0):.0f} jour(s).\n"
                               f"Renouvelez-le avant que les visiteurs voient une alerte de sécurité.\nAdresse : {url}"))
        return alerts
    if incident:
        return alerts   # still down: already alerted
    recent = store.last_checks(mid, threshold)
    if len(recent) >= threshold and not any(r["ok"] for r in recent):
        started = recent[-1]["ts"]
        store.start_incident(mid, started, result.get("error") or "")
        alerts.append((f"ALERTE : {name} est en panne",
                       f"ALERTE : {name} ne répond pas correctement.\n"
                       f"Depuis : {local_time(started, tz)} ({threshold} vérifications échouées de suite)\n"
                       f"Cause : {result.get('error') or 'inconnue'}\nAdresse : {url}"
                       + (f"\nCapture : {result['screenshot']}" if result.get("screenshot") else "")))
    return alerts


def send_email(subject, text, recipients, env=None):
    env = os.environ if env is None else env
    host = env.get("SMTP_HOST")
    if not host or not recipients:
        return False
    msg = EmailMessage()
    msg["Subject"] = f"[{PRODUCT}] {subject}"
    msg["From"] = env.get("SMTP_FROM") or env.get("SMTP_USER") or f"{PRODUCT}@localhost"
    msg["To"] = ", ".join(recipients)
    msg.set_content(text)
    port = int(env.get("SMTP_PORT") or (465 if env.get("SMTP_SSL") == "1" else 587))
    smtp_class = smtplib.SMTP_SSL if env.get("SMTP_SSL") == "1" else smtplib.SMTP
    with smtp_class(host, port, timeout=30) as smtp:
        if smtp_class is smtplib.SMTP and env.get("SMTP_STARTTLS", "1") == "1":
            smtp.starttls()
        if env.get("SMTP_USER"):
            smtp.login(env["SMTP_USER"], env.get("SMTP_PASSWORD", ""))
        smtp.send_message(msg)
    return True


def whatsapp_payload(to, text, env):
    if env.get("WHATSAPP_TEMPLATE"):
        return {"messaging_product": "whatsapp", "to": to, "type": "template",
                "template": {"name": env["WHATSAPP_TEMPLATE"],
                             "language": {"code": env.get("WHATSAPP_TEMPLATE_LANG", "fr")},
                             "components": [{"type": "body",
                                             "parameters": [{"type": "text", "text": text.replace("\n", " · ")}]}]}}
    return {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to,
            "type": "text", "text": {"preview_url": False, "body": text}}


def send_whatsapp(text, recipients, env=None, urlopen=urllib.request.urlopen):
    env = os.environ if env is None else env
    token, phone_id = env.get("WHATSAPP_TOKEN"), env.get("WHATSAPP_PHONE_ID")
    if not token or not phone_id or not recipients:
        return False
    url = f"https://graph.facebook.com/{env.get('WHATSAPP_API_VERSION', 'v26.0')}/{phone_id}/messages"
    sent = False
    for to in recipients:
        data = json.dumps(whatsapp_payload(to, text, env)).encode()
        req = urllib.request.Request(url, data=data, method="POST", headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=30) as resp:
                sent = sent or 200 <= resp.status < 300
        except urllib.error.HTTPError as e:   # never print the token or the message
            print(f"WhatsApp: envoi refusé (HTTP {e.code})", file=sys.stderr)
        except OSError as e:
            print(f"WhatsApp: envoi impossible ({type(e).__name__})", file=sys.stderr)
    return sent


def dispatch(alerts, settings, env=None):
    """Sends each alert by e-mail and WhatsApp; returns the channels that worked, per alert."""
    done = []
    for subject, text in alerts:
        channels = []
        try:
            if send_email(subject, text, settings.get("email_to") or [], env):
                channels.append("email")
        except (OSError, smtplib.SMTPException) as e:
            print(f"E-mail: envoi impossible ({type(e).__name__})", file=sys.stderr)
        if send_whatsapp(text, settings.get("whatsapp_to") or [], env):
            channels.append("whatsapp")
        print(f"{subject} -> {', '.join(channels) or 'aucun canal configuré'}")
        done.append(channels)
    return done
